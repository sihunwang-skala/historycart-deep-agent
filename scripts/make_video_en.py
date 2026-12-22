"""The English demo video: the same screens as the Korean one, with English titles and narration.

SCENE_SECONDS=<json list of scene lengths> python -m scripts.make_video_en
"""
import shutil
import tempfile
from pathlib import Path

from scripts import make_submission as m

m.VIDEO, m.NARRATION, m.TAGLINE = 'demo_en.mp4', 'NARRATION.en.md', 'The AI Agent that shops ahead of you'
m.SCENES = [
    ('chat.jpg', 'Your next list, prepared', 'Every time you shop, do you have to work out what to buy all over again? HistoryCart remembers your purchases and gets the next list ready for you.'),
    ('scroll_ideas.jpg', '66 things to ask', 'You can ask for exactly sixty-six things, each with a single sentence. Twelve ways to prepare your shopping, six to manage your list, eleven to save, and five to check prices.'),
    ('full_run.jpg', 'Shopping within budget', 'For example, say "get this week\'s shopping ready," and it fills your cart within your budget of sixty thousand won.'),
    ('console_feat1.jpg', 'Stocking up and hosting', "It does more than fill a cart. It flags what's running low, and handles seasonal items and guests."),
    ('console_feat2.jpg', 'Fits your life', 'It can also use your calendar, show nutrition facts, and trim food costs.'),
    ('console_feat3.jpg', 'Prices and meals', 'Or find cheaper products and family meals.'),
    ('scroll_products.jpg', 'All products', 'To browse yourself, all 2,467 products are sorted for you.'),
    ('key_me.jpg', 'What you told it, up to 12', 'It also uses up to twelve kinds of information you type in the chat, such as household size and brands you avoid.'),
    ('scroll_history.jpg', 'Two years of purchases', 'And it draws on about two years of purchases: what you bought, when, and for how much.'),
    ('full_detail.jpg', 'Your buying pattern', 'Tap a product to see your pattern. For example, you bought this rice bowl about every ten days.'),
    ('silent.jpg', 'Quiet when nothing changes', 'With that history, it watches quietly. For example, it is tracking eighteen products here, and stays silent if nothing changes.'),
    ('approval.jpg', 'A cheaper option when prices rise', 'When a usual product gets pricier, it finds a cheaper one. Say your dumplings go from 11,232 to 14,040 won. It offers one at 11,424 won and waits for your approval.'),
    ('recent.jpg', 'No alert if just bought', 'Not every increase deserves an alert. If Spam costs more, but you bought it six days ago, it lets that pass.'),
    ('budget.jpg', 'Adjusts to a new budget', 'Plans change too. Cut the budget in half, and it rebuilds the list.'),
    ('web_lab.jpg', 'Admin console', 'In the admin console you can inspect every step: runs, data, tools and users, and test new situations.'),
    ('web_bench.jpg', 'Benchmark', 'In tests on synthetic households, unnecessary suggestions were zero percent.'),
    ('console_numbers_en.jpg', 'Test results', 'It passed all 135 scenarios, and did nothing without approval.'),
    ('done.jpg', 'Less to think about, just decide', 'Less to think about. Just decide. This was HistoryCart.'),
]
m.TOPICS = {
    'chat.jpg': 'Your next list, prepared',
    'scroll_ideas.jpg': '66 things to ask',
    'full_run.jpg': 'Shopping within budget',
    'console_feat1.jpg': 'Stocking up and hosting',
    'console_feat2.jpg': 'Fits your life',
    'console_feat3.jpg': 'Prices and meals',
    'scroll_products.jpg': 'All products',
    'key_me.jpg': 'What you told it, up to 12',
    'scroll_history.jpg': 'Two years of purchases',
    'full_detail.jpg': 'Your buying pattern',
    'silent.jpg': 'Quiet when nothing changes',
    'approval.jpg': 'A cheaper option when prices rise',
    'recent.jpg': 'No alert if just bought',
    'budget.jpg': 'Adjusts to a new budget',
    'web_lab.jpg': 'Admin console',
    'web_bench.jpg': 'Benchmark',
    'console_numbers_en.jpg': 'Test results',
    'done.jpg': 'Less to think about, just decide',
}

NUMBERS = [('66', 'shopping requests'), ('13', 'LangChain tools'), ('8', 'event types'), ('7', 'data sources'),
           ('3,059', 'products'), ('135/135', 'scenarios passed'), ('10/10', 'duplicates blocked'), ('0', 'actions before approval')]


def numbers_card(tmp):
    cards = ''.join(f'<div><b>{n}</b><span>{label}</span></div>' for n, label in NUMBERS)
    html = tmp / 'numbers.html'
    html.write_text(f'<!doctype html><meta charset="utf-8"><style>{m.STYLE}html,body{{width:1260px;height:650px;margin:0;background:#f8f8f6}}'
                    'main{height:650px;display:grid;grid-template-columns:repeat(4,250px);grid-auto-rows:220px;gap:30px;align-content:center;justify-content:center}'
                    'main div{background:#fff;border:1px solid #eee;border-radius:18px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px}'
                    f'b{{font-size:54px;color:#b33a7a}}span{{font-size:20px;color:#555}}</style><main>{cards}</main>', 'utf8')
    png = tmp / 'numbers.png'
    m.chrome(['--window-size=1260,650', f'--screenshot={png}', html.as_uri()])
    m.subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(png), str(m.ROOT / 'docs' / 'screens' / 'console_numbers_en.jpg')], check=True)


def main():
    tmp = Path(tempfile.mkdtemp(prefix='video-en-'))
    try:
        numbers_card(tmp)
        m.video(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('video seconds', round(m.seconds(m.OUT / m.VIDEO), 1))


if __name__ == '__main__':
    main()
