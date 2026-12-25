"""BrainClip Studio consolidated tests. Run: python test_brainclip.py"""
import pathlib, re
ROOT = pathlib.Path(__file__).parent
WEB = ROOT / "web"

def read(p): return (ROOT / p).read_text(encoding="utf-8", errors="ignore")

def test_no_old_versions():
    names = [p.name for p in ROOT.iterdir()]
    assert not [n for n in names if re.match(r"README_BRAIN(_CLIP)?_V\d+", n)], names
    assert not [n for n in names if re.match(r"test_brain_v\d+", n)], names

def test_no_update_banner():
    for f in ["web/index.html", "web/app.js", "app.py"]:
        s = read(f)
        assert "update_available" not in s and "showUpdateBanner" not in s, f
        assert "update-banner" not in s, f

def test_english_ui():
    hinglish = r"\b(daalo|karo|nikalo|jaldi|purana|chahiye|nahi|banao|dekho|tayyar|taiyar|shuru|yahan|kaise|apna|apni|wala|wali|raha|rahi|gaya|gayi|kiya|hua|bhi|upar|neeche|beech|poori|seedhi|saaf|sirf|thoda|zyada|bahut|accha|theek|dabao|kholo|likho|pehle|dobara|hoga|saath|koi|hai|mein|aaya)\b"
    for f in ["web/index.html", "web/app.js"]:
        hits = re.findall(hinglish, read(f), flags=re.I)
        assert not hits, (f, hits[:10])

def test_overflow_and_theme_css():
    css = read("web/style.css")
    assert "overflow-wrap" in css and "text-overflow:ellipsis" in css.replace(" ", "")
    assert "min-width:0" in css.replace(" ", "")
    assert "#theme-toggle" in css and "translateX" in css  # sliding knob

def test_no_removed_sections():
    html = read("web/index.html")
    for bad in ["Choose Your Plan", "App Info", "Support / Donate", "credits-tracker"]:
        assert bad not in html, bad

def test_caption_styles_count():
    import caption_styles
    styles = getattr(caption_styles, "STYLES", None) or getattr(caption_styles, "CAPTION_STYLES", {})
    assert len(styles) >= 28, len(styles)

if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("All BrainClip tests passed")
