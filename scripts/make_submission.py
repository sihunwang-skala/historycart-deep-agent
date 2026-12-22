"""Builds the 10-page description (PDF) and the demo video from the real screenshots.

    python -m scripts.make_submission            needs Google Chrome, ffmpeg and macOS `say`
"""
import re
import shutil
import subprocess
import tempfile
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
      ('Model calls on silent and duplicate events', '조용한 사건의 모델 호출'), ('Latency median / max', '판단 시간 중앙값 / 최대'),
      ('Model calls per run (average)', '실행당 모델 호출')]


def pages():
    rows, head = measures()
    return [
        f'<h1>HistoryCart</h1><h2>살 이유가 생기면, 장바구니를 준비해 두는 에이전트</h2><p>2026 LangChain Personal Agent Hackathon · 팀 {TEAM}</p>'
        '<p>가격, 구매 주기, 예산, 취향을 지켜보다가 챙길 일이 생기면 다음 장보기를 준비합니다.</p>'
        + table(['원칙', '뜻'], [['바뀐 것만 알립니다', '이 고객에게 의미 있는 새 사실만'], ['준비까지 끝내고 알립니다', '목록·대체품·예산 확인을 마친 상태로'], ['결정은 사용자가 합니다', '승인 없이는 아무것도 하지 않고, 과정은 확인 가능']]),
        '<h1>해결하는 문제</h1><h2>사용자: 직장 때문에 장 볼 시간이 부족한 사람</h2><p>같은 간편식과 생필품을 몇 주마다 다시 삽니다. 목표는 시간을 덜 쓰고 예산 안에서 평소 먹는 것을 챙기는 것, 선호는 빼기로 한 브랜드와 상품을 지키는 것입니다.</p>'
        + table(['사용 전', '사용 후'], [['언제 떨어지는지 직접 기억', '살 때가 되면 목록이 준비됨'], ['가격을 매번 비교', '10% 이상 바뀔 때만 대체품까지 확인'],
                                          ['예산이 줄면 목록을 다시 짬', '바뀐 예산에 맞춘 목록을 제시'], ['모든 할인 알림', '결정할 것이 있을 때만 알림']]),
        '<h1>동작 구조</h1><div class="flow"><b>변화 감지<br>(장부 비교)</b>→<b>새 정보·관련성 판단<br>(코드, 모델 호출 0)</b>→<b>Deep Agent<br>조회·비교·준비</b>→<b>코드 검증</b>→<b>승인 대기<br>(LangGraph)</b>→<b>한 번만 실행</b></div>'
        + table(['담당', '하는 일'], [['코드', '중복 억제, 관련성, 예산·제외 검증, 승인 상태, 실행 1회'], ['Deep Agents', '무엇을 읽을지 결정, 비교, 목록 작성, 설명'],
                                        ['LangChain 도구 13개', '구매 이력·빈도·선호·가격·대체품·예산·과거 결정 조회, 목록 준비'], ['LangGraph', '승인 앞에서 멈추고 저장 후 이어서 실행']]),
        '<h1>Deep Agents가 수행하는 단계</h1><div style="height:560px">' + img('tools.jpg') + '</div><p><code>create_deep_agent</code> 1개. 파일·셸·하위 에이전트 도구는 제거했고, 실행 도구는 주지 않습니다.</p>',
        '<h1>정상 동작: 가격이 올랐을 때</h1><div style="height:560px">' + img('approval.jpg') + '</div><p>구매 시기와 가격 상승을 확인하고 더 저렴한 대체품까지 확인한 목록을 만든 뒤 승인을 기다립니다.</p>',
        '<h1>알리지 않는 장면</h1><h2>달라진 것 없음 · 방금 산 상품 · 같은 사건</h2><div style="display:flex;gap:10px;height:620px">' + ''.join(f'<div style="flex:1;height:620px">{img(n)}</div>' for n in ('silent.jpg', 'recent.jpg', 'duplicate.jpg')) + '</div><p>모두 모델을 부르지 않고 이유를 기록합니다.</p>',
        '<h1>개인화</h1><h2>예산을 6만 원에서 3만 원으로</h2><div style="height:470px">' + img('budget.jpg') + '</div><p>수량을 줄이고 일부를 보류합니다. 제외 브랜드는 담지 않고, 거절한 대체품은 원래 상품 값이 10% 이상 더 오르기 전에는 다시 권하지 않습니다.</p>',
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
    ('chat.jpg', '누구를 위한 것인가', '장 볼 시간이 부족한 사람을 위한 에이전트, 히스토리카트입니다. 원칙은 세 가지입니다. 바뀐 것만 알립니다. 알릴 때는 준비를 끝내 둡니다. 결정은 사용자가 합니다.'),
    ('silent.jpg', '지켜보는 상품', '평소 사는 상품을 지켜봅니다. 마지막으로 본 값과 다음에 살 때를 한눈에 보여 줍니다. 지금 확인을 눌러도 달라진 것이 없으면 모델을 부르지 않고 그대로 둡니다.'),
    ('approval.jpg', '의미 있는 변화', '이번에는 자주 사는 왕만두 값이 올랐습니다. 묻지 않아도 에이전트가 구매 시기와 가격을 확인하고, 더 저렴한 대체품까지 확인한 목록을 만들어 승인을 기다립니다.'),
    ('tools.jpg', 'Deep Agents의 실행 단계', '랭체인 딥 에이전트가 구매 빈도, 선호, 가격 기록, 대체품, 과거 결정을 직접 조회하고 예산을 계산한 순서입니다. 모든 단계가 기록에 남습니다.'),
    ('recent.jpg', '방금 샀다면', '방금 산 상품은 값이 올라도 지금 필요하지 않습니다. 이유만 기록하고 조용히 있습니다.'),
    ('rejected.jpg', '거절', '사용자가 거절하면 그 제안은 다시 실행할 수 없습니다. 거절한 대체품은 값이 더 오르기 전까지 다시 권하지 않습니다.'),
    ('duplicate.jpg', '중복', '같은 사건이 다시 도착해도 알림은 반복되지 않습니다.'),
    ('budget.jpg', '개인화', '예산을 삼만 원으로 줄이면 행동이 달라집니다. 수량을 줄이고 일부는 보류해 예산 안의 목록을 만듭니다.'),
    ('done.jpg', '결과', '승인하면 목록이 한 번만 저장됩니다. 주문이나 결제는 하지 않습니다. 살 이유가 생기면 장바구니를 준비해 두는 히스토리카트였습니다.'),
]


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


def video(tmp):
    """Silent video with the narration on screen; the voice is recorded by the presenter."""
    parts, script, clock = [], ['# Narration (record over submission/demo.mp4)', '', '| Time | Scene | Say |', '|---|---|---|'], 0.0
    for n, (shot, title, text) in enumerate(SCENES):
        css = STYLE + 'body{width:1280px;height:720px;background:#f8f8f6;position:relative;overflow:hidden}.s{position:absolute;top:10px;left:60px;width:420px;height:700px}.s img{max-width:420px;max-height:700px}.t{position:absolute;left:540px;right:60px;top:0;height:720px;display:flex;flex-direction:column;justify-content:center}h1{font-size:40px}.t p{font-size:28px;line-height:1.7;word-break:keep-all}'
        html, png, voice, clip = tmp / f'{n}.html', tmp / f'{n}.png', tmp / f'{n}.aiff', tmp / f'{n}.mp4'
        html.write_text(f'<!doctype html><meta charset="utf-8"><style>{css}</style><div class="s">{img(shot)}</div><div class="t"><h1>{title}</h1><p>{text}</p></div>', 'utf8')
        chrome(['--window-size=1280,720', f'--screenshot={png}', html.as_uri()])
        # The system voice is used only to measure how long the sentence takes to read.
        subprocess.run(['say', '-v', 'Yuna', '-r', '180', '-o', str(voice), text], check=True)
        length = seconds(voice) + 1.2
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', str(png), '-t', f'{length:.2f}', '-r', '30', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(clip)], check=True)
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
