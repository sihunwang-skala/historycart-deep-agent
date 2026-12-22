"""Builds the 10-page description (PDF) and the demo video from the real screenshots.

    python -m scripts.make_submission            needs Google Chrome, ffmpeg and macOS `say`
"""
import re
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'submission'
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
TEAM = 'WangSihun'
STYLE = """*{box-sizing:border-box}body{margin:0;font-family:'Apple SD Gothic Neo',sans-serif;color:#222}
h1{font-size:30px;margin:0 0 12px;color:#a8306f}h2{font-size:22px;margin:0 0 10px}p,li,td,th{font-size:15px;line-height:1.6}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;padding:6px 10px;text-align:left}th{background:#faf0f5}
img{display:block;max-width:100%;max-height:100%;margin:auto;border:1px solid #eee;border-radius:8px}
.flow{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.flow b{border:2px solid #a8306f;border-radius:10px;padding:10px 14px;font-size:14px}"""


def img(name):
    return f'<img src="{(ROOT / "docs" / "screens" / name).as_uri()}">'


def table(head, rows):
    return '<table><tr>' + ''.join(f'<th>{h}</th>' for h in head) + '</tr>' + ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>' for r in rows) + '</table>'


def measures():
    """The summary and cost tables of the latest evaluation, as written by the evaluation run."""
    text = (ROOT / 'docs' / 'EVALUATION.md').read_text('utf8')
    rows = {}
    for line in text.splitlines():
        m = re.match(r'\| ([^|]+?) \| ([^|]+?) \|$', line)
        if m and m[1] not in ('Measure', '---'):
            rows[m[1]] = m[2]
    head = re.search(r'Run at (\S+) on code commit `(\w+)`, model `([^`]+)`', text)
    return rows, head


KO = [('All cases that ran', '실행한 사례 통과'), ('All cases', '전체 사례 통과'), ('Not run (model API credit ran out)', '미실행 (API 잔액 소진)'), ('Meaningful events detected (no missed event)', '중요한 변화를 놓치지 않음'),
      ('Silent when it should be (no false alert)', '조용해야 할 때 조용함'), ('Duplicate events suppressed', '중복 사건 억제'),
      ('Budget and exclusion respected', '예산·제외 설정 지킴'), ('Nothing executed before approval', '승인 전 실행 없음'),
      ('Rejection, correction and repeat approval handled', '거절·정정·중복 승인 처리'), ('Proposed items backed by a tool result', '제안 상품에 조회 근거 있음'),
      ('Model calls on silent and duplicate events', '조용한 사건의 모델 호출'),
      ('Model calls per run (average)', '실행당 모델 호출')]


def pages():
    rows, head = measures()
    return [
        f'<h1>HistoryCart</h1><h2>살 이유가 생기면, 장바구니를 준비해 두는 에이전트</h2><p>2026 LangChain Personal Agent Hackathon · 팀 {TEAM}</p>'
        '<p>가격과 구매 주기, 예산, 취향을 지켜보다가 챙길 일이 생기면 다음 장보기를 알아서 준비합니다.</p>'
        + table(['원칙', '뜻'], [['바뀐 것만 알립니다', '이 고객에게 의미 있는 새 소식만 전합니다'], ['준비까지 끝내고 알립니다', '목록을 만들고 대체품과 예산까지 확인한 뒤 알립니다'], ['결정은 사용자가 합니다', '승인 전에는 실행하지 않으며, 과정은 언제든 확인할 수 있습니다']]),
        '<h1>해결하는 문제</h1><h2>사용자: 직장 때문에 장 볼 시간이 부족한 사람</h2><p>몇 주마다 같은 간편식과 생필품을 다시 삽니다. 바라는 것은 시간을 덜 들이면서 예산 안에서 평소 먹던 것을 챙기는 것, 그리고 빼기로 한 브랜드와 상품은 담지 않는 것입니다.</p>'
        + table(['사용 전', '사용 후'], [['언제 떨어질지 직접 기억해야 함', '살 때가 되면 목록이 준비되어 있음'], ['살 때마다 가격을 비교함', '10% 이상 바뀌면 대체품까지 확인해 줌'],
                                          ['예산이 줄면 목록을 다시 짬', '바뀐 예산에 맞춘 목록을 받음'], ['할인할 때마다 알림이 옴', '결정할 일이 있을 때만 알림이 옴']]),
        '<h1>동작 구조</h1><div class="flow"><b>변화 감지<br>(장부 비교)</b>→<b>새 정보·관련성 판단<br>(코드, 모델 호출 0)</b>→<b>Deep Agent<br>조회·비교·준비</b>→<b>코드 검증</b>→<b>승인 대기<br>(LangGraph)</b>→<b>한 번만 실행</b></div>'
        + table(['담당', '하는 일'], [['코드', '중복 억제, 관련성, 예산·제외 검증, 승인 상태, 실행 1회'], ['Deep Agents', '무엇을 읽을지 결정, 비교, 목록 작성, 설명'],
                                        ['LangChain 도구 13개', '구매 이력·빈도·선호·가격·대체품·예산·과거 결정 조회, 목록 준비'], ['LangGraph', '승인 앞에서 멈추고 저장 후 이어서 실행']]),
        '<h1>Deep Agents가 수행하는 단계</h1><div style="height:560px">' + img('tools.jpg') + '</div><p><code>create_deep_agent</code> 1개. 파일, 셸, 하위 에이전트 도구는 제거했으며 실행 도구는 아예 주지 않았습니다.</p>',
        '<h1>정상 동작: 가격이 올랐을 때</h1><div style="height:560px">' + img('approval.jpg') + '</div><p>구매 시기와 가격 상승을 확인하고, 더 저렴한 대체품까지 살펴 목록을 만든 뒤 승인을 기다립니다.</p>',
        '<h1>알리지 않는 장면</h1><h2>달라진 것 없음 · 방금 산 상품 · 같은 사건</h2><div style="display:flex;gap:10px;height:620px">' + ''.join(f'<div style="flex:1;height:620px">{img(n)}</div>' for n in ('silent.jpg', 'recent.jpg', 'duplicate.jpg')) + '</div><p>세 경우 모두 모델을 부르지 않고, 알리지 않은 이유만 기록합니다.</p>',
        '<h1>개인화</h1><h2>예산을 6만 원에서 3만 원으로</h2><div style="height:470px">' + img('budget.jpg') + '</div><p>수량을 줄이고 일부는 다음으로 미룹니다. 빼기로 한 브랜드는 담지 않으며, 거절한 대체품은 원래 상품 값이 10% 이상 더 오르기 전에는 다시 권하지 않습니다.</p>',
        '<h1>통제와 추적</h1><div style="height:380px">' + img('rejected.jpg') + '</div>'
        + table(['장치', '내용'], [['승인·수정·거절·취소', '사용자·세션·내용 해시에 묶임. 거절한 제안은 실행 불가'], ['정정', '값이 되돌아가면 이전 제안을 거두고 알림'], ['묶음 브리핑', '급하지 않은 제안 여러 건을 목록 하나로, 비어 있으면 침묵'],
                                     ['근거', '입력, 이전 상태, 도구 호출, 결과를 실행 기록에 저장. 출처 없는 금액은 말하지 않음'], ['LangSmith', '사건 1건이 trace 1건으로 기록됨 (실제 연결 확인)']]),
        '<h1>마지막 버전 평가</h1>' + table(['항목', '결과'], [[ko, rows[en]] for en, ko in KO if en in rows])
        + f'<p>합성 고객 5명, 실제 모델 {head[3]}, 코드 {head[2]}. 주요 장면은 3번씩 반복. 전체 사례: docs/evaluation/cases.jsonl</p>',
        '<h1>기존 자산 · 새 구현 · 알려진 한계</h1>' + table(['구분', '내용'], [
            ['기존', '구매 주기 분석, 가격·단위가격 비교, 대체품, 예산 최적화, 선호 저장, 검증, 대화 화면'],
            ['새 구현', 'Deep Agent와 도구, 변화 장부, 사건 관문, 승인 흐름, 기억, 에이전트 화면, 평가'],
            ['한계', '실시간 가격 연동 없음(로컬 재생·장부 비교). 합성 데이터. 데모 계정은 인증 없음. 서버 1대. 주문·결제 없음. 묶음 브리핑은 앱 안에서만 보이고 외부 발송 없음'],
            ['다음', '실시간 가격 수집, 브리핑 외부 발송, 실제 계정, 승인 후 주문 연결']]),
    ]


SCENES = [
    ('chat.jpg', '장보기, 매번 처음부터 하지 않도록', '장 볼 때마다 뭘 사야 할지 다시 떠올리시나요? 히스토리카트가 구매 이력을 기억하고 다음 장보기를 먼저 준비합니다.'),
    ('scroll_ideas.jpg', '66가지 장보기 기능', '기능은 66가지입니다. 장보기 챙기기와 절약, 가격 확인, 구매 기록, 가족 식단과 영양까지 말 한마디면 됩니다.'),
    ('full_run.jpg', '하나 실행해 보면', '이번 주 장보기를 부탁해 보면, 살 때가 된 상품을 골라 예산 60,000원 안에서 장을 봅니다.'),
    ('console_feat1.jpg', '챙기고 준비하기', '왼쪽부터 곧 떨어질 것을 알려 주고, 작년 이맘때 산 계절 상품을 챙기고, 손님 오는 주도 준비합니다.'),
    ('console_feat2.jpg', '생활에 맞추기', '장보기를 캘린더에 넣고, 영양 정보를 확인하고, 식비를 줄이는 방법도 골라 줍니다.'),
    ('console_feat3.jpg', '가격과 식단', '더 싼 상품을 찾아 주고, 입맛이 다른 가족의 식단을 맞추고, 값이 부담될 땐 다른 상품을 권합니다.'),
    ('scroll_products.jpg', '전체 상품', '전체 상품은 2,467개입니다. 나에게 맞는 순서로 정렬되고, 언제 샀는지와 곧 떨어지는지가 함께 보입니다.'),
    ('key_me.jpg', '사용자 정보 12가지 반영', '사용자 정보 12가지를 반영합니다. 가족 인원, 꼭 사는 상품, 안 사는 브랜드, 용량과 가격 취향, 드셔 본 평가까지 기억합니다.'),
    ('scroll_history.jpg', '구매 기록', '약 2년간의 데이터를 활용해 지난 구매를 반영합니다. 날짜별로 언제 무엇을 얼마에 샀는지 확인할 수 있습니다.'),
    ('full_detail.jpg', '그래프로 보는 구매 패턴', '상품을 누르면 마지막 구매일과 평균 구매 주기가 나옵니다. 작년 이맘때 산 날, 달마다 산 횟수를 올해와 작년으로 비교한 그래프, 가격 변화도 나옵니다.'),
    ('silent.jpg', '평소엔 조용히', '평소에는 상품 18개를 지켜보기만 합니다. 달라진 게 없으면 말을 걸지 않고, 꼭 살 것과 작년에 산 것은 표시해 둡니다.'),
    ('approval.jpg', '값이 오르면 대안까지', '평소에 사던 제품의 가격이 오르면, 더 저렴한 대체품을 찾아 드립니다. 왕만두가 11,232원에서 14,040원으로 오르자 11,424원짜리 상품을 제안하고, 승인을 기다립니다.'),
    ('recent.jpg', '이미 샀다면 기다립니다', '알리지 않는 예시도 있습니다. 스팸은 값이 올랐지만 엿새 전에 사셨습니다. 아직 필요 없다고 판단해 알리지 않습니다.'),
    ('budget.jpg', '예산까지 맞춥니다', '예산을 바꾸는 예시입니다. 6만 원에서 3만 원으로 줄이면, 수량을 줄이고 일부는 미뤄 다시 맞춥니다.'),
    ('web_lab.jpg', '운영 콘솔', '운영 콘솔에서는 실행 기록과 사용자, 데이터를 확인하고, 상황을 바꿔 판단을 시험해 볼 수 있습니다.'),
    ('web_bench.jpg', '필요 없는 추천은 하지 않게', '성능 시험을 예로 들면, 가상 가구의 구매 기록으로 시험했을 때 필요 없는 추천은 0퍼센트였습니다.'),
    ('console_numbers.jpg', '한눈에 보는 히스토리카트', '또 135가지 상황을 만들어 시험해 모두 통과했고, 승인하기 전에는 아무것도 실행하지 않았습니다.'),
    ('done.jpg', '고민은 덜고, 결정만 하세요', '고민은 덜고, 결정만 하세요. 히스토리카트.'),
]


# Extra seconds on screens that need time to be read or scrolled.
HOLD: dict[str, float] = {}
# Beside the phone: what this screen is, then its key words.
SIDE = {
    'chat.jpg': ('장보기를 미리 준비', ['구매 이력 기억', '장바구니', '가격 알림']),
    'scroll_ideas.jpg': ('장보기 기능 66가지', ['장보기·목록', '절약·가격', '구매 기록', '가족 식단·영양']),
    'full_run.jpg': ('예산 안에서 장보기', ['예산 60,000원', '살 때 된 상품']),
    'console_feat1.jpg': ('챙기고 준비하기', ['곧 떨어질 것', '계절 상품', '손님 준비']),
    'console_feat2.jpg': ('생활에 맞추기', ['캘린더', '영양 정보', '식비 줄이기']),
    'console_feat3.jpg': ('가격과 식단', ['더 싼 상품', '가족 식단', '오른 값 대안']),
    'scroll_products.jpg': ('전체 상품', ['2,467개', '나에게 맞는 순서', '떨어질 때 표시']),
    'key_me.jpg': ('사용자 정보 12가지', ['가족 인원', '꼭 사는 상품', '안 사는 브랜드', '용량·가격 취향']),
    'scroll_history.jpg': ('약 2년의 구매 기록', ['언제', '무엇을', '얼마에']),
    'full_detail.jpg': ('구매 패턴 그래프', ['구매 주기', '작년과 비교', '가격 변화']),
    'silent.jpg': ('달라진 게 없으면 조용히', ['상품 18개 지켜보기', '꼭 사는 것 표시', '작년에 산 것 표시']),
    'approval.jpg': ('값이 오르면 대안 제안', ['11,232원 → 14,040원', '대안 11,424원', '승인 후 반영']),
    'recent.jpg': ('최근에 샀으면 알리지 않음', ['6일 전 구매', '알림 없음']),
    'budget.jpg': ('바뀐 예산에 맞춤', ['6만 원 → 3만 원', '수량 조정', '일부 보류']),
    'done.jpg': ('결정은 사용자가', ['승인', '수정', '거절']),
}


def subtitles(clip, text, length, tmp, n):
    """Burn the spoken words, one line at a time, into the strip under the screen."""
    rows = [row for sentence in re.split(r'(?<=[.?])\s+', text) for row in textwrap.wrap(sentence, 46, break_long_words=False, break_on_hyphens=False)]
    spoken, at = max(length - 1.0, 1), 0.0
    inputs, graph, last = [], [], '0'
    for i, row in enumerate(rows):
        html, png = tmp / f'{n}-sub{i}.html', tmp / f'{n}-sub{i}.png'
        html.write_text(f'<!doctype html><meta charset="utf-8"><style>{STYLE}html,body{{width:1280px;height:720px;margin:0;overflow:hidden;background:#f8f8f6}}'
                        f'div{{height:60px;display:flex;align-items:center;justify-content:center;font-size:25px;font-weight:600;color:#222;white-space:nowrap}}</style><div>{row}</div>', 'utf8')
        chrome(['--window-size=1280,720', f'--screenshot={png}', html.as_uri()])
        end = at + spoken * len(row) / sum(map(len, rows))
        inputs += ['-i', str(png)]
        graph.append(f"[{i + 1}]crop=1280:60:0:0[c{i}];[{last}][c{i}]overlay=0:660:enable='between(t,{at:.2f},{length if i == len(rows) - 1 else end - 0.01:.2f})'[o{i}]")
        last, at = f'o{i}', end
    out = tmp / f'{n}-subbed.mp4'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(clip), *inputs, '-filter_complex', ';'.join(graph), '-map', f'[{last}]', '-r', '30',
                    '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', str(out)], check=True)
    out.replace(clip)



def chrome(args):
    subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars', *args], check=True, capture_output=True, timeout=90)


def seconds(path):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)], capture_output=True, text=True, check=True).stdout)


def pdf(tmp):
    body = ''.join(f'<section>{p}<footer>{n}</footer></section>' for n, p in enumerate(pages(), 1))
    css = STYLE + '@page{size:A4;margin:0}section{width:210mm;height:296mm;padding:18mm 16mm;position:relative;overflow:hidden;break-after:page}section>*+*{margin-top:14px}footer{position:absolute;bottom:8mm;right:14mm;font-size:12px;color:#999}'
    html = tmp / 'doc.html'
    html.write_text(f'<!doctype html><meta charset="utf-8"><style>{css}</style>{body}', 'utf8')
    chrome(['--no-pdf-header-footer', f'--print-to-pdf={OUT / "description.pdf"}', html.as_uri()])


# Every customer screen is shown in one phone. Each page is (screenshot, crop to 660 wide, may it scroll).
WIDE, TALL, VIEW = 330, 640, 612
TRIM = 'crop=iw-90:ih:45:0'
CHAT = 'crop=606:1290:72:66'


def popup(n):
    return f'crop=iw/3-30:ih:{n}*iw/3:0'


# 'fit' shows the whole picture; 'jump' and 'slow' scroll down to the bottom and wait there.
PHONE = {
    'chat.jpg': [('chat.jpg', CHAT, 'fit'), ('cart.jpg', CHAT, 'fit'), ('approval.jpg', TRIM, 'fit'), ('silent.jpg', 'crop=iw-90:1200:45:0', 'fit'), ('full_detail.jpg', 'null', 'fit')],
    'scroll_ideas.jpg': [('full_ideas.jpg', 'null', 'slow')],
    'full_run.jpg': [('full_run.jpg', 'null', 'jump')],
    **{f'console_feat{k}.jpg': [(f'console_feat{k}.jpg', popup(n), 'fit') for n in range(3)] for k in (1, 2, 3)},
    'scroll_products.jpg': [('full_products.jpg', 'null', 'slow')],
    'key_me.jpg': [('full_me.jpg', 'crop=660:1310:0:1190', 'fit')],
    'scroll_history.jpg': [('full_history.jpg', 'crop=660:ih-720:0:720', 'slow')],
    'full_detail.jpg': [('full_detail.jpg', 'null', 'jump')],
    'silent.jpg': [('silent.jpg', 'crop=iw-90:1200:45:0', 'jump')],
    'budget.jpg': [('budget.jpg', 'crop=iw-90:1430:45:0', 'jump')],
    **{f'{name}.jpg': [(f'{name}.jpg', TRIM, 'jump')] for name in ('approval', 'recent', 'done')},
    'tools.jpg': [('tools.jpg', TRIM, 'fit')],
}


def phone_clip(pages, frame, clip, length, tmp):
    each, inputs, graph = length / len(pages), [], []
    for i, (name, trim, mode) in enumerate(pages):
        still = tmp / f'page{i}.png'
        # White margins above and below keep every button clear of the rounded corners.
        fit = f'scale={WIDE}:{VIEW}:force_original_aspect_ratio=decrease' if mode == 'fit' else f'scale={WIDE}:-2'
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(ROOT / 'docs' / 'screens' / name), '-vf',
                        f"{trim},{fit},pad={WIDE}:'max(ih,{VIEW})':'(ow-iw)/2':'(oh-ih)/2':white,setsar=1", '-frames:v', '1', str(still)], check=True)
        inputs += ['-loop', '1', '-framerate', '30', '-t', f'{each + 0.5:.2f}', '-i', str(still)]
        # Scroll at an even, ordinary speed and stop at the bottom. The feature list goes all the way down in its scene.
        speed = f'max(300,(ih-{VIEW})/{max(each - 1.5, 1):.2f})' if name == 'full_ideas.jpg' else '300'
        seconds_moving = 99 if name == 'full_ideas.jpg' else 5  # a long list moves for five seconds, then rests
        move = f"'min(ih-{VIEW},{speed}*min(max(t-0.6,0),{seconds_moving}))'"
        graph.append(f"[{i}]crop={WIDE}:{VIEW}:0:{move},pad={WIDE}:{TALL}:0:{(TALL - VIEW) // 2}:white,format=yuv420p[p{i}]")
    last = 'p0'
    for i in range(1, len(pages)):
        graph.append(f'[{last}][p{i}]xfade=transition=slideleft:duration=0.4:offset={i * each:.2f}[x{i}]')
        last = f'x{i}'
    mask = tmp / 'phone-mask.png'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f'color=black:s={WIDE}x{TALL}', '-vf',
                    "format=gray,geq=lum='if(lte(hypot(max(max(30-X,X-(W-1-30)),0),max(max(30-Y,Y-(H-1-30)),0)),30),255,0)'", '-frames:v', '1', str(mask)], check=True)
    n = len(pages)
    graph.append(f'[{last}]format=rgba[s];[{n + 1}]format=gray[m];[s][m]alphamerge[r];[{n}][r]overlay=475:10')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', *inputs, '-loop', '1', '-framerate', '30', '-i', str(frame), '-loop', '1', '-framerate', '30', '-i', str(mask),
                    '-filter_complex', ';'.join(graph), '-t', f'{length:.2f}', '-r', '30', '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', str(clip)], check=True)


def page_turns(pages, html_of, clip, length, tmp):
    """Several admin pages in the same browser window, one after another."""
    each, inputs, graph, last = length / len(pages), [], [], '0'
    for i, page in enumerate(pages):
        html, png = tmp / f'web{i}.html', tmp / f'web{i}.png'
        html.write_text(html_of(ROOT / 'docs' / 'screens' / page), 'utf8')
        chrome(['--window-size=1280,720', f'--screenshot={png}', html.as_uri()])
        inputs += ['-loop', '1', '-framerate', '30', '-t', f'{each + 0.5:.2f}', '-i', str(png)]
        if i:
            graph.append(f'[{last}][{i}]xfade=transition=fade:duration=0.3:offset={i * each:.2f}[x{i}]')
            last = f'x{i}'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', *inputs, '-filter_complex', ';'.join(graph), '-map', f'[{last}]', '-t', f'{length:.2f}', '-r', '30',
                    '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', str(clip)], check=True)


def video(tmp):
    """Silent video with the narration on screen; the voice is recorded by the presenter."""
    parts, script, clock = [], ['# Narration (record over submission/demo.mp4)', '', '| Time | Scene | Say |', '|---|---|---|'], 0.0
    for n, (shot, title, text) in enumerate(SCENES):
        # The screen is large and the words are few: the presenter says the sentences.
        view = ROOT / 'docs' / 'screens' / shot
        css = STYLE + 'body{width:1280px;height:720px;background:#f8f8f6;margin:0;overflow:hidden}.s{width:1280px;height:660px;display:flex;align-items:center;justify-content:center}.s img{width:1260px;height:650px;object-fit:contain}.t{height:60px;display:flex;align-items:center;justify-content:center;gap:14px}b{font-size:24px;color:#b33a7a}span{font-size:20px;color:#555}'
        html, png, voice, clip = tmp / f'{n}.html', tmp / f'{n}.png', tmp / f'{n}.aiff', tmp / f'{n}.mp4'
        shown = f'<img src="{view.as_uri()}">'
        if shot.startswith('web_'):  # the admin page as it looks in a browser window
            shown = ('<div style="width:1180px;border:1px solid #d5d5d5;border-radius:12px;overflow:hidden;background:#fff;box-shadow:0 8px 30px #0002">'
                     '<div style="height:38px;background:#ececec;display:flex;align-items:center;gap:8px;padding:0 14px">'
                     + ''.join(f'<i style="width:12px;height:12px;border-radius:6px;background:{c}"></i>' for c in ('#ff5f57', '#febc2e', '#28c840'))
                     + '<span style="margin-left:14px;background:#fff;border-radius:8px;padding:3px 16px;font-size:14px;color:#555">HistoryCart /admin</span></div>'
                     f'<img src="{view.as_uri()}" style="display:block;width:100%;height:auto;max-height:600px;object-fit:cover;object-position:top"></div>')
        if shot in PHONE:
            shown = '<div style="width:346px;height:656px;border:8px solid #222;border-radius:38px;background:#fff"></div>'
        sides = ''
        if shot in SIDE:
            head, words = SIDE[shot]
            sides = (f'<div style="position:absolute;left:30px;width:400px;top:0;height:660px;display:flex;align-items:center;justify-content:flex-end;'
                     f'text-align:right;font-size:34px;font-weight:800;color:#b33a7a;word-break:keep-all">{head}</div>'
                     '<div style="position:absolute;left:850px;width:400px;top:0;height:660px;display:flex;flex-direction:column;justify-content:center;align-items:flex-start;gap:16px">'
                     + ''.join(f'<span style="font-size:24px;color:#333;background:#fff;border:2px solid #ecd3e0;border-radius:30px;padding:10px 22px">{w}</span>' for w in words)
                     + '</div>')
        html.write_text(f'<!doctype html><meta charset="utf-8"><style>{css}</style><div class="s">{shown}</div>{sides}', 'utf8')
        chrome(['--window-size=1280,720', f'--screenshot={png}', html.as_uri()])
        # The system voice is used only to measure how long the sentence takes to read.
        subprocess.run(['say', '-v', 'Yuna', '-r', '180', '-o', str(voice), text], check=True)
        length = seconds(voice) + 0.6 + HOLD.get(shot, 0)
        if os.environ.get('SCENE_SECONDS'):  # lengths measured from a recorded voice-over
            length = json.loads(Path(os.environ['SCENE_SECONDS']).read_text())[n]
        if shot in PHONE:
            phone_clip(PHONE[shot], png, clip, length, tmp)
        else:
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-framerate', '30', '-i', str(png), '-t', f'{length:.2f}', '-r', '30',
                            '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', str(clip)], check=True)
        if shot == 'web_lab.jpg':
            frame_html = html.read_text('utf8')
            page_turns(['web_trace.jpg', 'web_users.jpg', 'web_data.jpg', 'web_lab.jpg'],
                       lambda page: frame_html.replace(view.as_uri(), page.as_uri()), clip, length, tmp)
        subtitles(clip, text, length, tmp, n)
        script.append(f'| {int(clock // 60)}:{int(clock % 60):02d} | {title} | {text} |')
        clock += length
        parts.append(clip)
    listing = tmp / 'list.txt'
    listing.write_text(''.join(f"file '{p}'\n" for p in parts), 'utf8')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', str(listing), '-c', 'copy', str(OUT / 'demo.mp4')], check=True)
    (ROOT / 'docs' / 'NARRATION.md').write_text('\n'.join(script) + '\n', 'utf8')


def main():
    OUT.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='submission-'))
    try:
        pdf(tmp)
        video(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('video seconds', round(seconds(OUT / 'demo.mp4'), 1))


if __name__ == '__main__':
    main()
