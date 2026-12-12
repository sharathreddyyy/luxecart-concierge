"""ShelfStylist - Streamlit interface.

Design: the app looks and behaves like a boutique shelf. Picks hang as price
tags, each pick prints a receipt-style shelf check with the real numbers, and
the app shows its own verification report. Brand system from Assignment 8:
Ink Navy #1E2A38, Ivory #FBF8F4, Linen #F1ECE4, Shelf Gold #9C7A3C (large text
and graphics only), Gold Light #E9C77B (on navy), Verified Green #2F7D4F;
Fraunces (headings), Inter (body), IBM Plex Mono (tags).

The AI pipeline lives in concierge.py and is not changed by this file.
"""
import csv, html, io, os, re, urllib.parse
from datetime import datetime

import streamlit as st
import time

import concierge as C

HERE = os.path.dirname(os.path.abspath(__file__))
st.set_page_config(page_title="ShelfStylist · Only what's on the shelf", page_icon=os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "favicon.png"), layout="wide")


@st.cache_data
def load_data():
    return C.load_catalog(os.path.join(HERE, "data", "catalog.csv")), C.load_vocab(os.path.join(HERE, "data", "vocab.json"))


def secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return os.environ.get(name, default)


CATALOG, VOCAB = load_data()
API_KEY = secret("GEMINI_API_KEY")
MODELS = [m.strip() for m in secret("GEMINI_MODELS", "gemini-3.1-flash-lite,gemini-3.8-flash").split(",") if m.strip()]


@st.cache_resource
def _answers():
    return {}  # shared answer store: repeat questions are answered instantly from the checked result
ANSWERS = _answers()


def _ago(t):
    m = int((time.time() - t) // 60)
    return "just now" if m < 1 else ("1 minute ago" if m == 1 else (f"{m} minutes ago" if m < 60 else f"{m // 60} h {m % 60} min ago"))
SIZE_OPTIONS = {
    "Not sure / not needed": None,
    "XS": "XS", "S": "S", "M": "M", "L": "L", "XL": "XL",
    "US 6": "6", "US 7": "7", "US 8": "8", "US 9": "9", "US 10": "10", "US 11": "11",
    "One size (bags, watches, jewellery, sunglasses)": "One Size",
}
ONE = "One size (bags, watches, jewellery, sunglasses)"
EXAMPLES = [
    ("Weekend away", "Sunglasses for a summer weekend away, stylish but not flashy", 50, "Not sure / not needed"),
    ("Wedding guest", "Something elegant for a winter wedding, a dress I can actually dance in", 200, "M"),
    ("First week at the office", "A classic watch for my first week at a new office job, nothing too loud", 300, ONE),
    ("Graduation gift", "Earrings as a gift for my sister's graduation", 100, ONE),
]
MAX_REQUESTS_PER_VISIT = 25
LIVE_SITE = "https://sharathreddyyy.github.io/shelfstylist/"
LINKEDIN = "https://www.linkedin.com/in/sharath-reddy-8aab0a388/"
GITHUB = "https://github.com/sharathreddyyy"
EMAIL = "gsrsharathreddy@gmail.com"


ASSETS = {"shopper.png": "ShelfStylist_Visual1_Shopper.png", "shelf.png": "ShelfStylist_Visual2_Shelf.png",
          "owner.png": "ShelfStylist_Visual3_Owner.png", "hero.jpg": "hero_black.jpg", "walk.jpg": "band_walk.jpg"}


@st.cache_data
def _asset_b64(fname):
    path = os.path.join(HERE, "assets", fname)
    if not os.path.exists(path):
        return None
    import base64
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def site_img(name, w=1920):
    """Brand photo for a background. Uses the copy in assets/ when it is in the repo (fastest, never breaks);
    otherwise loads the same image from the ShelfStylist website."""
    local = _asset_b64(ASSETS.get(name, name))
    remote = (f"url('{LIVE_SITE}/_next/image?url=%2Fimages%2F{name}&w={w}&q=75'), "
              f"url('{LIVE_SITE}/images/{name}')")
    mime = 'jpeg' if name.endswith('.jpg') else 'png'
    return f"url('data:image/{mime};base64,{local}')" if local else remote
OCCASIONS = ["Wedding guest", "First week at the office", "Weekend away", "Graduation gift", "Date night", "Winter wedding"]

IN_STOCK = sum(1 for p in CATALOG if p["in_stock"])
CATEGORIES = sorted({p["category"] for p in CATALOG})

# Simple line icons per category (stroke uses the current text colour)
ICONS = {
    "dress": '<path d="M9 3h6l-1.2 4.5L19 21H5l5.2-13.5z"/>',
    "top": '<path d="M8.5 4 4 7l2 3.2 2-1V20h8V9.2l2 1L20 7l-4.5-3c-.6 1.4-2 2.2-3.5 2.2S9.1 5.4 8.5 4z"/>',
    "shirt": '<path d="M8.5 4 4 7l2 3.2 2-1V20h8V9.2l2 1L20 7l-4.5-3L12 8z"/><path d="M12 8v12"/>',
    "shoes": '<path d="M3 17.5V12l5 1.2 3.5 2.3 6.5 1.2c1.8.3 3 1.3 3 2.8H3z"/><path d="M3 12V8.5l5 1.5"/>',
    "bag": '<path d="M5 9h14l-1.2 11H6.2z"/><path d="M9 9V7.5a3 3 0 0 1 6 0V9"/>',
    "watch": '<circle cx="12" cy="12" r="5"/><path d="M12 9.6V12l1.6 1.2M9.5 7.6 10 3h4l.5 4.6M9.5 16.4 10 21h4l.5-4.6"/>',
    "sunglasses": '<circle cx="7" cy="13" r="3.4"/><circle cx="17" cy="13" r="3.4"/><path d="M10.4 12.4c1-.8 2.2-.8 3.2 0M3.6 12 2.5 8.5M20.4 12l1.1-3.5"/>',
    "jewellery": '<circle cx="12" cy="6" r="2.2"/><path d="M12 8.2v2.3"/><path d="M12 10.5 8.8 15.8a3.6 3.6 0 1 0 6.4 0z"/>',
}


def icon(cat, size=22):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS.get(cat, ICONS["bag"])}</svg>')


def esc(x):
    """Escape for HTML and stop Streamlit from reading $ as a maths formula."""
    return html.escape(str(x)).replace("$", "&#36;")


# Product photos: the demo catalog comes from DummyJSON (Assignment 3), which hosts a photo of every product.
_DJ_CAT = {("dress", "women"): "womens-dresses", ("sunglasses", "unisex"): "sunglasses", ("bag", "women"): "womens-bags",
           ("jewellery", "women"): "womens-jewellery", ("shirt", "men"): "mens-shirts", ("shoes", "men"): "mens-shoes",
           ("shoes", "women"): "womens-shoes", ("top", "women"): "tops", ("watch", "men"): "mens-watches",
           ("watch", "women"): "womens-watches"}
_BY_ID = {p["product_id"]: p for p in CATALOG}
_BY_NAME = {p["name"]: p for p in CATALOG}


def photo_url(p):
    row = _BY_ID.get(p.get("product_id")) or _BY_NAME.get(p.get("name")) or p
    cat = _DJ_CAT.get((row.get("category"), row.get("gender")))
    if not cat:
        return ""
    slug = urllib.parse.quote(str(row["name"]).strip().lower().replace(" ", "-"), safe="-")
    return f"https://cdn.dummyjson.com/product-images/{cat}/{slug}/thumbnail.webp"


def photo(p, cls, fallback_size):
    """Product photo with the brand icon as a fallback if the image cannot load."""
    url = photo_url(p)
    ic = icon(p.get("category", "bag"), fallback_size)
    if not url:
        return f'<div class="{cls} noimg">{ic}</div>'
    return (f'<div class="{cls}"><img src="{url}" alt="{esc(p.get("name", ""))}" loading="lazy" '
            f'><span class="fb">{ic}</span></div>')


def money(x):
    return f"&#36;{x:,.2f}"


def md(text):
    return str(text).replace("$", "\\$")


def show(markup):
    """Render one block of HTML. Kept on a single line so Markdown never turns it into a code block."""
    st.markdown(" ".join(markup.split()), unsafe_allow_html=True)


# ---------------------------------------------------------------- styles
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Bodoni+Moda:ital,opsz,wght@0,6..96,400..700;1,6..96,400..700&family=DM+Sans:wght@400;500;600;700&family=Anonymous+Pro:wght@400;700&display=swap');
:root{--bk:#161517;--sf:#1D1C20;--sf2:#25242A;--ln:#34323A;--pw:#F0ECE7;--pe:#D6B391;--gd:#F7E491;--rd:#9E1A3C;--nv:#2B304A;--mu:#ABA397;--gold:#D6B391;--goldl:#F7E491;}
html,body,[data-testid="stAppViewContainer"],[data-testid="stMarkdownContainer"],button,input,textarea,select,label,p{font-family:'DM Sans',system-ui,sans-serif;}
[data-testid="stAppViewContainer"],[data-testid="stApp"]{background:var(--bk);color:var(--pw);}
[data-testid="stHeader"]{background:transparent;}
[data-testid="stToolbar"]{display:none;}
.block-container{max-width:100%!important;padding:1rem clamp(1rem,3vw,3.5rem) 3rem!important;}
h1,h2,h3,h4{font-family:'Bodoni Moda',Georgia,serif!important;color:var(--pw)!important;font-weight:500!important;letter-spacing:0;}
.mono{font-family:'Anonymous Pro',ui-monospace,monospace;letter-spacing:.16em;text-transform:uppercase;}
[data-testid="stCaptionContainer"],.stCaption,small{color:var(--mu)!important;}

/* hero: outfit photo + black overlay, same as the brand website */
.ss-hero{position:relative;border-radius:4px;overflow:hidden;color:var(--pw);background-color:var(--bk);background-size:cover;background-position:center 30%;
  display:grid;grid-template-columns:1.15fr .85fr;gap:2rem;align-items:center;padding:clamp(2.2rem,5vw,4.5rem) clamp(1.6rem,5vw,5rem);min-height:clamp(540px,82vh,900px);border-bottom:1px solid var(--pe);}
.ss-hero>*{position:relative;z-index:1;}
.ss-wm{position:absolute!important;right:4%;top:6%;display:flex;gap:1.2rem;align-items:flex-end;opacity:.55;z-index:0!important;pointer-events:none;}
.ss-logo{font-family:'Bodoni Moda',serif;font-size:clamp(1.3rem,2.2vw,1.9rem);letter-spacing:.38em;color:var(--pw);font-weight:400;}
.ss-logo small{display:block;font-style:italic;letter-spacing:.05em;font-size:.9rem;color:var(--pe)!important;margin-top:.3rem;}
.ss-kicker{color:var(--pe);font-size:.78rem;margin-top:2.2rem;}
.ss-h1{font-family:'Bodoni Moda',serif;font-weight:500;font-size:clamp(2.3rem,5vw,4.6rem);line-height:1.04;margin:.6rem 0 1rem;color:var(--pw);text-shadow:0 2px 24px rgba(0,0,0,.5);}
.ss-h1 i{color:var(--pe);font-weight:400;}
.ss-lede{color:#E6E0D7;font-size:clamp(1rem,1.2vw,1.18rem);line-height:1.6;max-width:38rem;font-weight:500;text-shadow:0 1px 12px rgba(0,0,0,.6);}
.ss-ctas{display:flex;gap:.7rem;flex-wrap:wrap;margin-top:1.6rem;}
.ss-cta{display:inline-block;border-radius:999px;padding:.75rem 1.3rem;font-weight:600;font-size:.92rem;text-decoration:none!important;}
.ss-cta.p{background:var(--pe);color:var(--bk)!important;}
.ss-cta.g{border:1px solid rgba(240,236,231,.6);color:var(--pw)!important;}
/* replay card: pick lines like the website */
.ss-replay{max-width:500px;width:100%;justify-self:end;background:rgba(18,17,20,.78);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border:1px solid rgba(240,236,231,.12);border-top:2px solid var(--pe);border-radius:8px;padding:1.4rem 1.45rem;color:var(--pw);box-shadow:0 24px 50px rgba(0,0,0,.45);}
.ss-replay .lb{font-size:.68rem;color:var(--pe);}
.ss-replay .q{font-family:'Bodoni Moda',serif;font-style:italic;font-size:1.3rem;line-height:1.35;margin:.5rem 0 .3rem;animation:rise .7s ease-out both;}
.ss-replay .q:after{content:"";display:inline-block;width:2px;height:1.05em;background:var(--pe);margin-left:3px;vertical-align:-2px;animation:blink 1s steps(1) infinite;}
.ss-replay .bd{font-family:'Anonymous Pro',monospace;font-size:.74rem;color:var(--mu);letter-spacing:.1em;margin-bottom:.8rem;}
.ss-replay .row{display:flex;justify-content:space-between;align-items:center;gap:.6rem;border-top:1px solid var(--ln);padding:.6rem .1rem;font-family:'Anonymous Pro',monospace;font-size:.95rem;opacity:0;animation:rise .5s ease-out forwards;}
.ss-replay .row .ok{color:var(--pe);font-size:.78rem;letter-spacing:.06em;margin-left:.6rem;}
.ss-replay .r1{animation-delay:.9s}.ss-replay .r2{animation-delay:1.3s}.ss-replay .r3{animation-delay:1.7s}
.ss-replay .vf{display:inline-block;margin-top:.6rem;border:1px solid var(--pe);color:var(--pe);font-family:'Anonymous Pro',monospace;font-size:.7rem;letter-spacing:.14em;border-radius:999px;padding:.25rem .7rem;opacity:0;animation:rise .5s ease-out 2.1s forwards;}
.ss-replay .cap{font-size:.76rem;color:var(--mu);font-style:italic;margin-top:.6rem;}
@keyframes rise{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
@keyframes blink{50%{opacity:0}}
/* occasion ribbon */
.ss-ribbon{overflow:hidden;border-top:1px solid var(--ln);border-bottom:1px solid var(--ln);margin:0;padding:.75rem 0;}
.ss-ribbon .tr{display:flex;gap:2.4rem;width:max-content;animation:slide 30s linear infinite;}
.ss-ribbon span{font-family:'Bodoni Moda',serif;font-style:italic;color:var(--pw);font-size:1.1rem;white-space:nowrap;}
.ss-ribbon span:before{content:"✦";color:var(--pe);font-style:normal;margin-right:2.4rem;font-size:.75rem;}
@keyframes slide{to{transform:translateX(-50%)}}
@media (prefers-reduced-motion:reduce){.ss-ribbon .tr,.ss-replay .q,.ss-replay .row,.ss-replay .vf{animation:none;opacity:1}}
/* photo band */
.ss-band{border-radius:4px;overflow:hidden;background-color:var(--bk);background-size:cover;background-position:center 45%;padding:3rem 2.6rem;color:var(--pw);margin:.8rem 0 1.2rem;border-top:1px solid var(--pe);}
.ss-band .k{color:var(--pe);font-size:.72rem;font-weight:700;}
.ss-band h2{color:var(--pw)!important;font-size:clamp(1.9rem,3.6vw,2.8rem)!important;margin:.35rem 0 .5rem!important;text-shadow:0 2px 20px rgba(0,0,0,.5);}
.ss-band p{color:#E6E0D7;max-width:38rem;margin:0;font-weight:500;}

/* proof strip */
.ss-proof{display:grid;grid-template-columns:repeat(4,1fr);gap:0;margin:1.6rem 0 1.4rem;border-top:1px solid var(--ln);border-bottom:1px solid var(--ln);}
.ss-proof div{padding:1.1rem 1.1rem;border-right:1px solid var(--ln);}
.ss-proof div:last-child{border-right:none;}
.ss-proof b{display:block;font-family:'Bodoni Moda',serif;font-weight:500;font-size:2.1rem;color:var(--pe);line-height:1.1;}
.ss-proof span{font-size:.85rem;color:var(--mu);}
.ss-src{font-size:.76rem;color:var(--mu);font-style:italic;margin:-.6rem 0 1rem;}

/* section heads */
.ss-sec{display:flex;align-items:center;gap:.8rem;margin:1.8rem 0 .7rem;}
.ss-sec .n{color:var(--pe);font-size:.78rem;}
.ss-sec h3{margin:0!important;font-size:1.7rem!important;}
.ss-sec .ln{flex:1;height:1px;background:var(--pe);opacity:.45;}

/* form */
[data-testid="stForm"]{background:var(--sf);border:1px solid var(--ln)!important;border-top:2px solid var(--pe)!important;border-radius:8px;padding:1.4rem 1.5rem;}
.stTextArea textarea,.stNumberInput input,[data-baseweb="select"]>div,[data-baseweb="input"]{background:var(--bk)!important;color:var(--pw)!important;border-radius:6px!important;border-color:var(--ln)!important;}
.stTextArea textarea::placeholder{color:#7d776e!important;}
[data-testid="stWidgetLabel"] p,label p{color:var(--pw)!important;font-weight:500;}
.stButton>button{border-radius:999px!important;border:1px solid var(--pe)!important;background:transparent!important;color:var(--pw)!important;font-weight:500;}
.stButton>button:hover{background:rgba(214,179,145,.12)!important;}
.stFormSubmitButton>button,.stButton>button[kind="primary"],.stDownloadButton>button{background:var(--pe)!important;color:var(--bk)!important;border:none!important;border-radius:999px!important;padding:.75rem 1rem!important;font-weight:700;letter-spacing:.02em;}
.stFormSubmitButton>button:hover{background:#E2C4A6!important;}
.stFormSubmitButton>button p,.stDownloadButton>button p{color:var(--bk)!important;}
.stTabs [data-baseweb="tab-list"]{gap:1.6rem;border-bottom:1px solid var(--ln);}
[role="tablist"] button p,[role="tablist"] [role="tab"] p,.stTabs button[role="tab"] p{font-family:'Anonymous Pro',monospace!important;text-transform:uppercase;letter-spacing:.14em;font-size:.84rem!important;color:var(--mu)!important;}
[role="tablist"] [aria-selected="true"] p{color:var(--pw)!important;font-weight:700;}
.stTabs [data-baseweb="tab-highlight"]{background:var(--pe)!important;}
.stTabs [data-baseweb="tab-border"]{background:var(--ln)!important;}

/* thinking */
.ss-think{display:flex;gap:.6rem;flex-wrap:wrap;background:var(--sf);border:1px solid var(--ln);border-radius:8px;padding:1rem 1.2rem;color:var(--pw);align-items:center;}
.ss-think .st{font-family:'Anonymous Pro',monospace;font-size:.76rem;letter-spacing:.1em;text-transform:uppercase;border:1px solid var(--pe);color:var(--pe);border-radius:999px;padding:.35rem .8rem;animation:pulse 1.8s ease-in-out infinite;}
.ss-think .st:nth-child(3){animation-delay:.6s}.ss-think .st:nth-child(4){animation-delay:1.2s}
@keyframes pulse{0%,100%{opacity:.45}50%{opacity:1}}

/* result header */
.ss-res{display:flex;justify-content:space-between;align-items:flex-end;gap:1rem;flex-wrap:wrap;margin:1.6rem 0 .5rem;}
.ss-res h2{margin:0!important;font-size:2.3rem!important;}
.ss-res .meta{font-size:.76rem;color:var(--mu);}
.ss-note{background:var(--sf);border-left:2px solid var(--pe);border-radius:0 6px 6px 0;padding:.65rem .95rem;color:var(--pw);font-size:.9rem;margin:.45rem 0;}

/* pick card */
.ss-pick{display:flex;background:var(--sf);border:1px solid var(--ln);border-radius:6px;margin:1rem 0;overflow:hidden;animation:drop .55s ease-out both;}
.ss-pick:nth-of-type(2){animation-delay:.1s}.ss-pick:nth-of-type(3){animation-delay:.2s}
@keyframes drop{from{opacity:0;transform:translateY(-10px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){.ss-pick{animation:none}}
.ss-stub{width:118px;flex-shrink:0;background:linear-gradient(180deg,#201F24,#18171B);border-right:1px solid var(--ln);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:.5rem;color:var(--pe);padding:1rem 0;}
.ss-stub .rk{font-family:'Bodoni Moda',serif;font-size:2.4rem;font-weight:400;color:var(--pw);line-height:1;}
.ss-stub .cat{font-family:'Anonymous Pro',monospace;font-size:.62rem;letter-spacing:.14em;text-transform:uppercase;color:var(--mu);}
.ss-body{flex:1;padding:1.2rem 1.4rem;min-width:0;}
.ss-top{display:flex;justify-content:space-between;gap:1rem;align-items:flex-start;}
.ss-name{font-family:'Bodoni Moda',serif;font-weight:500;font-size:1.55rem;color:var(--pw);line-height:1.15;}
.ss-facts{color:var(--mu);font-size:.88rem;margin:.25rem 0 .75rem;}
.ss-quote{font-family:'Bodoni Moda',serif;font-style:italic;font-size:1.12rem;line-height:1.5;color:#E9E3DA;border-left:2px solid var(--pe);padding-left:.85rem;margin:.2rem 0 .85rem;}
.ss-why{font-size:.87rem;color:var(--mu);} .ss-why b{color:var(--pw);}
.ss-ring{--p:0;width:72px;height:72px;border-radius:50%;flex-shrink:0;display:grid;place-items:center;background:conic-gradient(var(--pe) calc(var(--p)*1%),var(--ln) 0);}
.ss-ring>div{width:58px;height:58px;border-radius:50%;background:var(--sf);display:flex;flex-direction:column;align-items:center;justify-content:center;}
.ss-ring b{font-family:'Bodoni Moda',serif;font-size:1.3rem;color:var(--pw);line-height:1;font-weight:500;}
.ss-ring span{font-family:'Anonymous Pro',monospace;font-size:.52rem;color:var(--mu);letter-spacing:.12em;margin-top:2px;}
.ss-receipt{border-top:1px solid var(--ln);margin-top:.9rem;padding-top:.4rem;font-family:'Anonymous Pro',monospace;font-size:.82rem;color:var(--pw);}
.ss-receipt div{display:flex;justify-content:space-between;gap:1rem;padding:.25rem 0;border-bottom:1px dashed var(--ln);}
.ss-receipt div:last-child{border-bottom:none;}
.ss-receipt .ok{color:var(--pe);font-weight:700;}
.ss-receipt .low{color:var(--gd);font-weight:700;}

/* report */
.ss-report{background:var(--sf);border:1px solid var(--ln);border-top:2px solid var(--pe);color:var(--pw);border-radius:8px;padding:1.3rem 1.5rem;margin:1.3rem 0;}
.ss-report h4{color:var(--pw)!important;margin:0 0 .9rem!important;font-size:1.35rem!important;}
.ss-steps{display:grid;grid-template-columns:repeat(3,1fr);gap:.9rem;}
.ss-step{background:var(--bk);border:1px solid var(--ln);border-radius:6px;padding:.85rem .95rem;}
.ss-step .h{color:var(--pe);font-size:.72rem;margin-bottom:.4rem;}
.ss-step p{margin:0;color:#D9D3CA;font-size:.86rem;line-height:1.5;}
.ss-step p b{color:var(--pw);}
.ss-foot{color:var(--mu);font-size:.74rem;margin-top:.9rem;}

/* states */
.ss-state{border-radius:6px;padding:1.2rem 1.4rem;margin:1rem 0;border:1px solid var(--ln);background:var(--sf);}
.ss-state .h{font-family:'Bodoni Moda',serif;font-weight:500;font-size:1.45rem;color:var(--pw);margin-bottom:.35rem;}
.ss-state p{margin:0;color:var(--mu);}
.ss-ask{border-left:3px solid var(--pe);} .ss-none{border-left:3px solid var(--gd);} .ss-err{border-left:3px solid var(--rd);}
.ss-near{display:flex;align-items:center;gap:.9rem;background:var(--sf);border:1px dashed var(--pe);border-radius:6px;padding:.75rem .95rem;margin:.6rem 0;color:var(--pw);}
.ss-near .miss{font-family:'Anonymous Pro',monospace;font-size:.76rem;color:var(--gd);margin-top:.15rem;}

/* shelf tab */
.ss-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:.9rem;margin-top:.7rem;}
.ss-item{background:var(--sf);border:1px solid var(--ln);border-radius:6px;padding:.95rem 1rem;position:relative;transition:border-color .2s;}
.ss-item:hover{border-color:var(--pe);}
.ss-item .ic{color:var(--pe);}
.ss-item .nm{font-weight:600;color:var(--pw);font-size:.94rem;margin:.35rem 0 .15rem;line-height:1.3;}
.ss-item .pr{font-family:'Anonymous Pro',monospace;font-weight:700;color:var(--pe);font-size:1.05rem;}
.ss-item .tg{font-family:'Anonymous Pro',monospace;font-size:.68rem;letter-spacing:.08em;text-transform:uppercase;margin-top:.4rem;color:var(--mu);}
.ss-item.off{opacity:.45;}
.badge{display:inline-block;border-radius:999px;padding:.12rem .55rem;}
.b-in{border:1px solid var(--pe);color:var(--pe);}.b-low{border:1px solid var(--gd);color:var(--gd);}.b-out{border:1px solid var(--ln);color:var(--mu);}

/* how it works */
.ss-how{display:grid;grid-template-columns:repeat(4,1fr);gap:.9rem;}
.ss-how div{background:var(--sf);border:1px solid var(--ln);border-top:2px solid var(--pe);border-radius:6px;padding:1.1rem 1.15rem;}
.ss-how .n{color:var(--pe);}
.ss-how h5{font-family:'Bodoni Moda',serif;color:var(--pw);margin:.3rem 0 .4rem;font-size:1.25rem;font-weight:500;}
.ss-how p{margin:0;font-size:.88rem;color:var(--mu);line-height:1.55;}
.ss-rules{background:var(--sf);border:1px solid var(--ln);border-radius:6px;padding:1rem 1.2rem;margin-top:.9rem;}
.ss-rules div{font-family:'Anonymous Pro',monospace;font-size:.82rem;color:var(--pw);padding:.35rem 0;border-bottom:1px dashed var(--ln);}
.ss-rules div:last-child{border-bottom:none;}

[data-testid="stDataFrame"]{border:1px solid var(--ln);border-radius:6px;}
.ss-footer{margin-top:2.8rem;border-top:1px solid var(--pe);padding:2.2rem 0 1.4rem;color:var(--mu);font-size:.84rem;position:relative;overflow:hidden;}
.ss-footer h2{color:var(--pw)!important;font-size:2.6rem!important;margin:0 0 .3rem!important;}
.ss-footer h2 i{color:var(--pe);}
.ss-links{display:flex;gap:1.3rem;flex-wrap:wrap;margin:1rem 0;}
.ss-values{display:flex;gap:.5rem;flex-wrap:wrap;margin:.7rem 0 1rem;}
.ss-values span{border:1px solid rgba(214,179,145,.55);color:var(--pe);border-radius:999px;padding:.28rem .75rem;font-size:.74rem;font-family:'Anonymous Pro',monospace;letter-spacing:.08em;text-transform:uppercase;}
.ss-fine{border-top:1px solid var(--ln);padding-top:.9rem;font-size:.76rem;color:#8d867b;}
.ss-footer a{color:var(--pe);text-decoration:none;}
.ss-sig{font-family:'Bodoni Moda',serif;letter-spacing:.38em;color:var(--pw);font-size:1rem;margin-bottom:.8rem;}

@media (max-width:760px){
  .ss-hero{grid-template-columns:1fr;padding:1.8rem 1.3rem;min-height:0;gap:1.4rem;}
  .ss-wm{display:none!important;}
  .ss-replay{justify-self:stretch;max-width:none;}
  .ss-kicker{margin-top:1.2rem;}
  .ss-band{padding:1.9rem 1.3rem;}
  .ss-proof,.ss-steps,.ss-how{grid-template-columns:1fr 1fr;}
  .ss-proof div:nth-child(2){border-right:none;}
  .ss-stub{width:70px;}.ss-stub .rk{font-size:1.7rem;}.ss-stub .cat{display:none;}
  .ss-ring{width:58px;height:58px}.ss-ring>div{width:46px;height:46px}
}

/* product photos */
.ss-stub{width:190px!important;justify-content:flex-start!important;padding:1rem .9rem!important;}
.ss-stub .ph{width:100%;aspect-ratio:1;border-radius:4px;background:#F0ECE7;overflow:hidden;display:flex;align-items:center;justify-content:center;margin-bottom:.4rem;}
.ss-stub .ph,.ss-near .nph,.ss-item .iph{position:relative;}
.ss-stub .ph img,.ss-near .nph img,.ss-item .iph img{position:relative;z-index:1;width:100%;height:100%;object-fit:contain;display:block;background:#F0ECE7;color:transparent;font-size:0;}
.ss-stub .ph .fb,.ss-near .nph .fb,.ss-item .iph .fb{position:absolute;inset:0;display:flex;z-index:0;}
.ss-stub .ph .fb,.ss-near .nph .fb,.ss-item .iph .fb,.noimg{align-items:center;justify-content:center;color:var(--pe);}
.ss-stub .ph.noimg{background:#201F24;}
.ss-stub .rk{font-size:1.7rem!important;}
.ss-near .nph{width:64px;height:64px;flex-shrink:0;border-radius:4px;background:#F0ECE7;overflow:hidden;display:flex;align-items:center;justify-content:center;}
.ss-item .iph{width:100%;aspect-ratio:4/3;border-radius:4px;background:#F0ECE7;overflow:hidden;display:flex;align-items:center;justify-content:center;margin-bottom:.6rem;}
@media (max-width:760px){.ss-stub{width:96px!important;padding:.6rem!important;}.ss-stub .rk{font-size:1.2rem!important;}}
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------- hero
import brand as BR

HERO_BG = ("linear-gradient(90deg,rgba(22,21,23,.92) 0%,rgba(22,21,23,.72) 48%,rgba(22,21,23,.45) 100%), "
           "linear-gradient(180deg,rgba(22,21,23,.2) 0%,rgba(22,21,23,0) 60%,#161517 100%), " + site_img("hero.jpg"))
ribbon = "".join(f"<span>{o}</span>" for o in OCCASIONS * 2)
show(f"""
<div class="ss-hero" style="background-image:{HERO_BG}">
  <div class="ss-wm" aria-hidden="true">{BR.DRESS_WM}{BR.KURTA_WM}{BR.SHIRT_WM}</div>
  <div>
    <div class="ss-logo">SHELF STYLIST<small>only what’s on the shelf</small></div>
    <div class="ss-kicker mono">In stock · Your size · Your budget</div>
    <div class="ss-h1">A personal stylist that only recommends what's <i>on your shelf.</i></div>
    <div class="ss-lede">Describe what you need in your own words. ShelfStylist suggests up to three pieces from this boutique's real catalog, each one checked for price, size and stock before you see it.</div>
    <div class="ss-ctas"><a class="ss-cta p" href="{LIVE_SITE}" target="_blank">Visit the brand website ↗</a><a class="ss-cta g" href="mailto:{EMAIL}?subject=ShelfStylist%20pilot">Start a free 30-day pilot</a></div>
  </div>
  <div class="ss-replay" aria-label="Replay of a real request to this app">
    <div class="lb mono">What are you shopping for?</div>
    <div class="q">“Sunglasses for a summer weekend away, stylish but not flashy”</div>
    <div class="bd">BUDGET &#36;50 · SIZE NOT NEEDED</div>
    <div class="row r1"><span>Black Sun Glasses</span><span>&#36;29.99<span class="ok">IN STOCK ✓</span></span></div>
    <div class="row r2"><span>Classic Sun Glasses</span><span>&#36;24.99<span class="ok">ONLY A FEW LEFT ✓</span></span></div>
    <div class="row r3"><span>Sunglasses</span><span>&#36;22.99<span class="ok">IN STOCK ✓</span></span></div>
    <span class="vf">3 OF 3 CHECKED ON THE SHELF</span>
    <div class="cap">Replay of a real request to the live app.</div>
  </div>
</div>
<div class="ss-ribbon" aria-hidden="true"><div class="tr">{ribbon}</div></div>
<div class="ss-proof" style="margin-top:1.2rem">
  <div><b>3 checks</b><span>price, size and stock re-checked on every pick</span></div>
  <div><b>0</b><span>invented products in our October 2026 pipeline test</span></div>
  <div><b>Up to 3</b><span>picks per request; fewer when fewer truly fit</span></div>
  <div><b>{IN_STOCK} / {len(CATALOG)}</b><span>pieces in stock right now in the demo catalog</span></div>
</div>
<div class="ss-src">Figures from our own tests of the ShelfStylist pipeline; the shelf count is read live from the catalog.</div>
""")

if "history" not in st.session_state:
    st.session_state.history = []
for k, v in (("req_text", ""), ("req_budget", 150), ("req_size", "Not sure / not needed")):
    if k not in st.session_state:
        st.session_state[k] = v


def use_example(i):
    _, t, b, s = EXAMPLES[i]
    st.session_state.req_text, st.session_state.req_budget, st.session_state.req_size = t, b, s


def section(num, title):
    show(f'<div class="ss-sec"><span class="n mono">{num}</span><h3>{esc(title)}</h3><span class="ln"></span></div>')


# ---------------------------------------------------------------- result renderers
def render_pick(i, p, budget):
    score = max(0, min(100, int(p["match_score"])))
    low = p["stock"] != "In stock"
    brand = esc(p["brand"]) + " · " if p["brand"] else ""
    color = " · " + esc(p["color"].title()) if p["color"] else ""
    stock_line = (f'<span class="low">{esc(p["stock"]).upper()} ✓</span>' if low else '<span class="ok">IN STOCK ✓</span>')
    show(f"""
<div class="ss-pick">
  <div class="ss-stub">{photo(p, "ph", 40)}<div class="rk">{i:02d}</div><div class="cat">{esc(p["category"])}</div></div>
  <div class="ss-body">
    <div class="ss-top">
      <div><div class="ss-name">{esc(p["name"])}</div>
      <div class="ss-facts">{brand}{esc(p["category"].title())}{color}</div></div>
      <div class="ss-ring" style="--p:{score}"><div><b>{score}</b><span>MATCH</span></div></div>
    </div>
    <div class="ss-quote">&ldquo;{esc(p["note"])}&rdquo;</div>
    <div class="ss-why"><b>Why this pick:</b> {esc(p["reason"])}</div>
    <div class="ss-receipt">
      <div><span>PRICE {money(p["price_usd"])} ≤ {money(budget)}</span><span class="ok">✓</span></div>
      <div><span>SIZE {esc(p["size"]).upper()}</span><span class="ok">✓</span></div>
      <div><span>STOCK</span>{stock_line}</div>
    </div>
  </div>
</div>""")


def render_report(res):
    it = res.intent or {}
    style = ", ".join(it.get("style_tags", [])) or "-"
    checks = res.checks or []
    matched = esc(checks[0]) if checks else "No catalog search was needed."
    verified = "<br>".join(esc(c) for c in checks[1:]) or "No picks to verify."
    show(f"""
<div class="ss-report">
  <h4>Shelf check report</h4>
  <div class="ss-steps">
    <div class="ss-step"><div class="h mono">01 · Understood</div>
      <p>{esc(it.get("summary") or "-")}<br><b>Looking for:</b> {esc(it.get("category", "-"))} · <b>Occasion:</b> {esc(it.get("occasion") or "-")} · <b>Style:</b> {esc(style)}</p></div>
    <div class="ss-step"><div class="h mono">02 · Matched the shelf</div><p>{matched}</p></div>
    <div class="ss-step"><div class="h mono">03 · Verified</div><p>{verified}</p></div>
  </div>
  <div class="ss-foot mono">Answered in {res.seconds} s · prices, sizes and stock come from the catalog, never from the AI's wording</div>
</div>""")


# ---------------------------------------------------------------- tabs
tab_find, tab_shelf, tab_how, tab_history = st.tabs(["Find pieces", "The shelf", "How it works", "Your session"])

with tab_find:
    section("01", "Tell us what you need")
    st.caption("Not sure how to start? Tap an example to fill the form:")
    cols = st.columns(len(EXAMPLES))
    for i, (label, *_rest) in enumerate(EXAMPLES):
        cols[i].button(label, key=f"ex{i}", on_click=use_example, args=(i,), use_container_width=True)

    with st.form("request"):
        text = st.text_area("What are you shopping for?", key="req_text", height=96,
                            placeholder='For example: "An understated dress for a winter wedding, nothing flashy"',
                            help="Mention the kind of piece and the occasion. Style words like understated, bold or classic help too.")
        c1, c2 = st.columns(2)
        budget = c1.number_input("Your maximum budget (USD)", key="req_budget", min_value=0, max_value=100000, step=10,
                                 help="We never show anything above this amount.")
        size_label = c2.selectbox("Your size", list(SIZE_OPTIONS.keys()), key="req_size",
                                  help="Clothing uses XS to XL, shoes use US sizes. Bags, watches, jewellery and sunglasses are one size.")
        submitted = st.form_submit_button("Check the shelf for me", type="primary", use_container_width=True)

    if submitted:
        size = SIZE_OPTIONS[size_label]
        problems = C.validate_request(text, budget, size)
        if len(st.session_state.history) >= MAX_REQUESTS_PER_VISIT:
            problems.append("You have reached the limit of requests for this visit. Please refresh the page to start again.")
        if problems:
            show('<div class="ss-state ss-ask"><div class="h">A little more, please</div><p>'
                 + "<br>".join(esc(p) for p in problems) + "</p></div>")
        else:
            wait = st.empty()
            with wait.container():
                show('<div class="ss-think"><span class="mono" style="font-size:.76rem;color:#ABA397">Your stylist is</span>'
                     '<span class="st">01 reading your request</span><span class="st">02 matching the shelf</span>'
                     '<span class="st">03 checking price, size, stock</span></div>')
            ckey = (" ".join(text.lower().split()), float(budget), size or "")
            saved = ANSWERS.get(ckey)
            if saved and time.time() - saved["at"] < 6 * 3600:
                res, from_saved = saved["res"], saved
            else:
                res, from_saved = C.run_concierge(text, budget, size, CATALOG, VOCAB, API_KEY, MODELS), None
                if res.status in ("ok", "no_match"):
                    ANSWERS[ckey] = {"res": res, "at": time.time(), "clock": datetime.now().strftime("%H:%M")}
                    if len(ANSWERS) > 200:
                        ANSWERS.pop(next(iter(ANSWERS)))
            wait.empty()
            if from_saved:
                show(f'<div class="ss-note"><b>Same question as earlier.</b> ShelfStylist kept the answer it checked {_ago(from_saved["at"])} '
                     f'(that run took {res.seconds} s), so it shows instantly. Same catalog, same price, size and stock checks.</div>')
            st.session_state.history.append({
                "time": datetime.now().strftime("%H:%M"), "request": text.strip(), "budget_usd": budget,
                "size": size or "-", "outcome": {"ok": "Pieces found", "needs_clarification": "Question asked",
                                                  "no_match": "Nothing fits", "error": "Service busy"}[res.status],
                "pieces": "; ".join(f"{p['name']} (${p['price_usd']:g})" for p in res.picks),
                "seconds": res.seconds})

            if res.status == "ok":
                n = len(res.picks)
                show(f'<div class="ss-res"><h2>Your shelf check</h2><div class="meta mono">{n} of 3 picks · answered in {res.seconds} s</div></div>')
                for note in res.notes:
                    show(f'<div class="ss-note">{esc(note)}</div>')
                if n < 3:
                    show(f'<div class="ss-note"><b>Why {n} and not 3?</b> Only {n} piece{"s" if n > 1 else ""} {"were" if n > 1 else "was"} a strong match and passed every check. '
                         'ShelfStylist shows fewer picks rather than padding the list with pieces that do not fit.</div>')
                for i, p in enumerate(res.picks, 1):
                    render_pick(i, p, budget)
            elif res.status == "needs_clarification":
                show(f'<div class="ss-state ss-ask"><div class="h">One quick question before we choose</div><p>{esc(res.message)}</p></div>')
            elif res.status == "no_match":
                show(f'<div class="ss-state ss-none"><div class="h">Nothing on the shelf fits all your limits</div><p>{esc(res.message)}</p></div>')
                for note in res.notes:
                    show(f'<div class="ss-note">{esc(note)}</div>')
                if res.near_misses:
                    st.caption("Closest pieces we have. They miss one of your limits, so they are not shown as matches:")
                    for p in res.near_misses:
                        show(f'<div class="ss-near">{photo(p, "nph", 26)}'
                             f'<div><b>{esc(p["name"])}</b> · {money(p["price_usd"])}<div class="miss">MISSES: {esc(p["why_not"]).upper()}</div></div></div>')
            else:
                show(f'<div class="ss-state ss-err"><div class="h">The stylist is busy</div><p>{esc(res.message)} Nothing was saved or charged.</p></div>')

            if res.intent or res.checks:
                render_report(res)

with tab_shelf:
    band = "linear-gradient(90deg,rgba(22,21,23,.9),rgba(22,21,23,.55)), " + site_img("walk.jpg")
    show(f'<div class="ss-band" style="background-image:{band}"><div class="k mono">Honest by design</div><h2>The shelf comes first.</h2>'
         '<p>ShelfStylist only recommends pieces from this catalog. If the boutique does not carry something, it says so instead of inventing it.</p></div>')
    pick = st.selectbox("Show", ["All categories"] + [c.title() for c in CATEGORIES], label_visibility="collapsed")
    items = [p for p in CATALOG if pick == "All categories" or p["category"] == pick.lower()]
    items = sorted(items, key=lambda p: (not p["in_stock"], p["category"], p["price_usd"]))
    cards = []
    for p in items:
        if not p["in_stock"]:
            badge, cls = '<span class="badge b-out">Off the shelf · never recommended</span>', " off"
        elif p["stock_status"] == "low_stock":
            badge, cls = '<span class="badge b-low">Only a few left</span>', ""
        else:
            badge, cls = '<span class="badge b-in">In stock</span>', ""
        sizes = "One size" if p["sizes"] == ["One Size"] else " · ".join(p["sizes"])
        cards.append(f'<div class="ss-item{cls}">{photo(p, "iph", 30)}'
                     f'<div class="nm">{esc(p["name"])}</div><div class="pr">{money(p["price_usd"])}</div>'
                     f'<div class="tg">{esc(p["category"])} · {esc(sizes)}</div><div class="tg">{badge}</div></div>')
    show('<div class="ss-grid">' + "".join(cards) + "</div>")
    st.caption(f"Demo catalog of {len(CATALOG)} pieces built from public test data (Assignment 3). Clothing sizes XS to XL, shoes US 6 to 11; bags, watches, jewellery and sunglasses are one size. Prices are demo prices.")

with tab_how:
    section("03", "Behind the seams")
    show("""
<div class="ss-how">
  <div><div class="n mono" style="font-size:.72rem">Step 01</div><h5>Understand</h5><p>AI reads the occasion, size and budget in the shopper's own words. Unclear requests get one short question instead of a guess.</p></div>
  <div><div class="n mono" style="font-size:.72rem">Step 02</div><h5>Filter the shelf</h5><p>Code keeps only pieces that are in stock, in that size and within that budget.</p></div>
  <div><div class="n mono" style="font-size:.72rem">Step 03</div><h5>Style</h5><p>AI picks up to 3 of those real pieces and writes a short note in the boutique's voice.</p></div>
  <div><div class="n mono" style="font-size:.72rem">Step 04</div><h5>Verify</h5><p>Code re-checks every pick against the catalog before the shopper sees it.</p></div>
</div>
<div class="ss-rules">
  <div>RULE 01 · Any product the AI suggests that is not in the catalog is removed</div>
  <div>RULE 02 · Price, size and stock are re-checked for every pick before it is shown</div>
  <div>RULE 03 · Up to 3 picks; fewer when fewer pieces truly fit, never padded</div>
  <div>RULE 04 · Notes that mention prices, sizes or pushy sales words are rewritten by code</div>
</div>""")

with tab_history:
    section("04", "Your session")
    if not st.session_state.history:
        st.write("Nothing yet. Your requests and their outcomes will appear here, so you can compare or download them.")
    else:
        st.dataframe(st.session_state.history, hide_index=True, use_container_width=True)
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(st.session_state.history[0].keys()))
        w.writeheader(); w.writerows(st.session_state.history)
        st.download_button("Download as a spreadsheet (CSV)", buf.getvalue(), file_name="shelfstylist_requests.csv", mime="text/csv")

show(f"""
<div class="ss-footer">
  <div class="ss-sig">SHELF STYLIST</div>
  <div class="mono" style="color:var(--pe);font-size:.72rem">Try ShelfStylist in your boutique</div>
  <h2>Your shelf, <i>styled.</i></h2>
  <div class="ss-values"><span>Honest by design</span><span>The shelf comes first</span><span>Personal, not pushy</span><span>Show the why</span><span>Simple for owners</span></div>
  <div class="ss-links"><a href="{LIVE_SITE}" target="_blank">Brand website ↗</a><a href="mailto:{EMAIL}">{EMAIL}</a><a href="{LINKEDIN}" target="_blank">LinkedIn ↗</a><a href="{GITHUB}" target="_blank">GitHub ↗</a></div>
  <div class="ss-fine">© 2026 ShelfStylist · a startup brand project for INFO 7375 Branding &amp; AI, Northeastern University. Requests are sent to Google's Gemini service; please do not include personal details. Demo catalog of {len(CATALOG)} pieces built from public test data; prices are demo prices.</div>
</div>""")
