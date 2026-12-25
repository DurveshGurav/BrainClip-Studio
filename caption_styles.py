"""Caption styles (data only, no heavy library) - read by both clipper.py and app.py."""
# Each style: how the active word (the one being spoken) looks + how the rest look.
# active   -> override tags applied to the active word
# idle     -> override tags for normal/idle words (may be empty)
# cap_style-> extra fields for the [V4+ Styles] 'Cap' line (Outline, Shadow, BackColour, BorderStyle)
CAPTION_STYLES = {
    "bold_pop": {  # default - yellow word, pop scale
        "label": "Bold Pop",
        "active": "{\\c&H0000F0FF&\\fscx80\\fscy80\\t(0,120,\\fscx118\\fscy118)}",
        "idle": "",
        "back": "&H00000000", "border_style": 1, "outline": 9, "shadow": 3,
    },
    "classic_dark": {  # plain white, no highlight (straightforward, subtitle-like)
        "label": "Classic Dark",
        "active": "", "idle": "",
        "back": "&H00000000", "border_style": 1, "outline": 7, "shadow": 2,
    },
    "marker_sweep": {  # purple highlighter-marker box behind the active word
        "label": "Marker Sweep",
        "active": "{\\c&H00FFFFFF&\\3c&H00D7935B&\\bord10}", "idle": "",
        "back": "&H00000000", "border_style": 1, "outline": 7, "shadow": 1,
    },
    "negative_keywords": {  # the rest dull grey, only the active word bright white
        "label": "Negative Keywords",
        "active": "{\\c&H00FFFFFF&}", "idle": "{\\c&H00A0A0A0&}",
        "back": "&H00000000", "border_style": 1, "outline": 7, "shadow": 1,
    },
    "karaoke_green": {  # active word pops green (karaoke-style)
        "label": "Karaoke",
        "active": "{\\c&H0070E552&\\fscx82\\fscy82\\t(0,100,\\fscx115\\fscy115)}", "idle": "",
        "back": "&H00000000", "border_style": 1, "outline": 8, "shadow": 2,
    },
    "chip_background": {  # solid rounded-look box chip behind the active word
        "label": "Chip Background",
        "active": "{\\c&H00000000&\\3c&H00FFFFFF&\\bord18\\shad0}", "idle": "",
        "back": "&H00000000", "border_style": 1, "outline": 7, "shadow": 1,
    },
    "breathe": {  # gentle scale pulse, subtle
        "label": "Breathe",
        "active": "{\\fscx92\\fscy92\\t(0,200,\\fscx108\\fscy108)\\t(200,400,\\fscx100\\fscy100)}", "idle": "",
        "back": "&H00000000", "border_style": 1, "outline": 7, "shadow": 2,
    },
    "elastic": {  # overshoot bounce scale
        "label": "Elastic",
        "active": "{\\c&H0000F0FF&\\fscx60\\fscy60\\t(0,90,\\fscx130\\fscy130)\\t(90,160,\\fscx95\\fscy95)\\t(160,220,\\fscx108\\fscy108)\\t(220,280,\\fscx100\\fscy100)}",
        "idle": "", "back": "&H00000000", "border_style": 1, "outline": 8, "shadow": 2,
    },
    "soft_cut": {  # minimal thin outline, orange active
        "label": "Soft Cut",
        "active": "{\\c&H001F6BF2&}", "idle": "{\\c&H00E8E8E8&}",
        "back": "&H00000000", "border_style": 1, "outline": 5, "shadow": 1,
    },
}
DEFAULT_CAPTION_STYLE = "bold_pop"

# ---- 19 more styles (28 total). The first styles keep their order so saved settings stay valid. ----
CAPTION_STYLES.update({
    "karaoke_gold": {"label":"Karaoke Gold","active":"{\\c&H0000D7FF&\\fscx82\\fscy82\\t(0,110,\\fscx118\\fscy118)}","idle":"","back":"&H00000000","border_style":1,"outline":9,"shadow":3},
    "neon_glow": {"label":"Neon Glow","active":"{\\c&H00FFFF00&\\3c&H00FF00FF&\\bord6\\blur3}","idle":"{\\c&H00FFFFFF&}","back":"&H00000000","border_style":1,"outline":6,"shadow":0},
    "minimal_white": {"label":"Minimal White","active":"{\\c&H00FFFFFF&}","idle":"{\\c&H00D8D8D8&}","back":"&H00000000","border_style":1,"outline":4,"shadow":1,"size_scale":0.82},
    "highlight_box": {"label":"Highlight Box","active":"{\\c&H00000000&\\3c&H0000F0FF&\\bord16\\shad0}","idle":"","back":"&H00000000","border_style":1,"outline":7,"shadow":1},
    "typewriter": {"label":"Typewriter","active":"{\\c&H0000FF7F&}","idle":"{\\c&H00E8E8E8&}","back":"&H00000000","border_style":1,"outline":5,"shadow":2,"font":"Courier New","size_scale":0.88},
    "outline_thick": {"label":"Outline Thick","active":"{\\c&H0000A5FF&\\bord14}","idle":"","back":"&H00000000","border_style":1,"outline":12,"shadow":0},
    "gradient_pop": {"label":"Gradient Pop","active":"{\\c&H00FF7F50&\\fscx85\\fscy85\\t(0,120,\\fscx120\\fscy120)}","idle":"{\\c&H00FFC0CB&}","back":"&H00000000","border_style":1,"outline":8,"shadow":3},
    "shadow_soft": {"label":"Shadow Soft","active":"{\\c&H00FFFFFF&}","idle":"{\\c&H00E0E0E0&}","back":"&H80000000","border_style":1,"outline":3,"shadow":6},
    "comic_burst": {"label":"Comic Burst","active":"{\\c&H0000FFFF&\\fscx70\\fscy70\\t(0,90,\\fscx135\\fscy135)\\t(90,170,\\fscx110\\fscy110)}","idle":"","back":"&H00000000","border_style":1,"outline":10,"shadow":4,"font":"Comic Sans MS"},
    "news_lower": {"label":"News Lower-Third","active":"{\\c&H000000FF&}","idle":"{\\c&H00000000&}","back":"&H00FFFFFF","border_style":3,"outline":10,"shadow":0,"size_scale":0.78},
    "podcast_clean": {"label":"Podcast Clean","active":"{\\c&H0000D7FF&}","idle":"{\\c&H00FFFFFF&}","back":"&H00000000","border_style":1,"outline":7,"shadow":2,"size_scale":0.94},
    "gaming_bold": {"label":"Gaming Bold","active":"{\\c&H0000FF00&\\fscx80\\fscy80\\t(0,100,\\fscx125\\fscy125)}","idle":"","back":"&H00000000","border_style":1,"outline":11,"shadow":4},
    "stream_chat": {"label":"Stream Chat","active":"{\\c&H00FF00BF&}","idle":"{\\c&H00FFFFFF&}","back":"&H60000000","border_style":3,"outline":8,"shadow":0,"size_scale":0.86},
    "motivation_serif": {"label":"Motivation Serif","active":"{\\c&H0000D7FF&\\i1}","idle":"{\\c&H00F5F0E6&}","back":"&H00000000","border_style":1,"outline":6,"shadow":3,"font":"Georgia","size_scale":0.92},
    "hinglish_pop": {"label":"Hinglish Pop","active":"{\\c&H0000A5FF&\\fscx78\\fscy78\\t(0,110,\\fscx122\\fscy122)}","idle":"{\\c&H00FFFFFF&}","back":"&H00000000","border_style":1,"outline":10,"shadow":3},
    "subtitle_classic": {"label":"Subtitle Classic","active":"","idle":"","back":"&H80000000","border_style":3,"outline":6,"shadow":0,"size_scale":0.76},
    "word_pop": {"label":"Word-by-Word Pop","active":"{\\c&H00FFFFFF&\\fscx55\\fscy55\\t(0,80,\\fscx140\\fscy140)\\t(80,150,\\fscx115\\fscy115)}","idle":"{\\c&H00666666&}","back":"&H00000000","border_style":1,"outline":9,"shadow":3},
    "background_pill": {"label":"Background Pill","active":"{\\c&H00FFFFFF&\\3c&H008B008B&\\bord18\\shad0}","idle":"{\\c&H00FFFFFF&\\3c&H00333333&\\bord18\\shad0}","back":"&H00000000","border_style":1,"outline":7,"shadow":0},
    "rainbow_word": {"label":"Rainbow Word","active":"{\\c&H00FF00FF&\\fscx85\\fscy85\\t(0,130,\\fscx120\\fscy120)}","idle":"{\\c&H0000FFFF&}","back":"&H00000000","border_style":1,"outline":9,"shadow":3},
})

# CSS-like colours for the gallery preview (the exported ASS is built from the tags above)
_PREVIEW = {
 "bold_pop":("#fff","#f0ff00","transparent"),"classic_dark":("#fff","#fff","transparent"),
 "marker_sweep":("#fff","#fff","#5b93d7"),"negative_keywords":("#a0a0a0","#fff","transparent"),
 "karaoke_green":("#fff","#52e570","transparent"),"chip_background":("#fff","#000","#fff"),
 "breathe":("#fff","#fff","transparent"),"elastic":("#fff","#f0ff00","transparent"),
 "soft_cut":("#e8e8e8","#f26b1f","transparent"),"karaoke_gold":("#fff","#ffd700","transparent"),
 "neon_glow":("#fff","#00ffff","transparent"),"minimal_white":("#d8d8d8","#fff","transparent"),
 "highlight_box":("#fff","#000","#f0ff00"),"typewriter":("#e8e8e8","#7fff00","transparent"),
 "outline_thick":("#fff","#ffa500","transparent"),"gradient_pop":("#ffc0cb","#ff7f50","transparent"),
 "shadow_soft":("#e0e0e0","#fff","transparent"),"comic_burst":("#fff","#ffff00","transparent"),
 "news_lower":("#000","#ff0000","#fff"),"podcast_clean":("#fff","#ffd700","transparent"),
 "gaming_bold":("#fff","#00ff00","transparent"),"stream_chat":("#fff","#bf00ff","rgba(0,0,0,.55)"),
 "motivation_serif":("#f5f0e6","#ffd700","transparent"),"hinglish_pop":("#fff","#ffa500","transparent"),
 "subtitle_classic":("#fff","#fff","rgba(0,0,0,.6)"),"word_pop":("#666","#fff","transparent"),
 "background_pill":("#fff","#fff","#8b008b"),"rainbow_word":("#ffff00","#ff00ff","transparent"),
}
for _k,_v in CAPTION_STYLES.items():
    _fg,_act,_bg = _PREVIEW.get(_k,("#fff","#ffd700","transparent"))
    _v["preview"] = {"fg":_fg,"active":_act,"bg":_bg,"font":_v.get("font","Arial")}


