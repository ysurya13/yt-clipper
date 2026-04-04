import os
import json

def hex_to_ass(hex_color):
    """
    Converts #RRGGBB or #RRGGBBAA to ASS color format &H(AA)BBGGRR.
    ASS colors are in BGR order.
    """
    hex_color = hex_color.lstrip('#')
    if len(hex_color) == 6:
        r, g, b = hex_color[:2], hex_color[2:4], hex_color[4:6]
        return f"&H00{b}{g}{r}"
    elif len(hex_color) == 8:
        r, g, b, a = hex_color[:2], hex_color[2:4], hex_color[4:6], hex_color[6:8]
        # ASS alpha is inverted? Actually &H<alpha><blue><green><red>
        # 00 is opaque, FF is transparent.
        # We'll stick to 00 (opaque) for now as requested.
        return f"&H00{b}{g}{r}"
    return "&H00FFFFFF"

def get_alignment(pos):
    """
    Maps top, middle, bottom to ASS alignment codes.
    2: Bottom-center, 5: Middle-center, 8: Top-center
    """
    mapping = {
        "top": 8,
        "middle": 5,
        "bottom": 2
    }
    return mapping.get(pos.lower(), 2)

def generate_ass_header(style_config, style_name="Default"):
    """
    Generates the ASS file header and styles based on theme config.
    """
    title_font = "Arial Black"
    primary_color = hex_to_ass(style_config.get("subtitleColor", "#00FFFF"))
    back_color = hex_to_ass(style_config.get("subtitleBgColor", "#000000"))
    font_size = style_config.get("subtitleFontSize", 60)
    alignment = get_alignment(style_config.get("subtitlePosition", "bottom"))
    
    # MarginV adjustment based on position
    margin_v = 150
    if alignment == 8: margin_v = 100 # Top
    if alignment == 5: margin_v = 0   # Middle
    if alignment == 2: margin_v = 150 # Bottom

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 720\n"
        "PlayResY: 1280\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
    )
    
    # Main Subtitle Style
    header += (
        f"Style: {style_name},{title_font},{font_size},{primary_color},&H00FFFFFF,{back_color},{back_color},"
        f"1,0,0,0,100,100,0,0,1,3,1,{alignment},50,50,{margin_v},1\n"
    )
    
    # Hook Title Style (often larger and centered)
    title_color = hex_to_ass(style_config.get("titleColor", "#800000"))
    title_bg = hex_to_ass(style_config.get("titleBgColor", "#FFFF00"))
    title_font_size = style_config.get("titleFontSize", 96)
    title_alignment = get_alignment(style_config.get("titlePosition", "middle"))
    
    title_margin_v = 100
    if title_alignment == 8: title_margin_v = 120
    if title_alignment == 5: title_margin_v = 0
    if title_alignment == 2: title_margin_v = 120

    header += (
        f"Style: Title,{title_font},{title_font_size},{title_color},&H000000FF,{title_bg},{title_bg},"
        f"1,0,0,0,100,100,3,0,3,30,0,{title_alignment},80,80,{title_margin_v},1\n\n"
    )
    
    header += "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    return header

def format_ass_time(seconds):
    total_cs = int(round(seconds * 100))
    h  = total_cs // 360000
    m  = (total_cs % 360000) // 6000
    s  = (total_cs % 6000) // 100
    cs = total_cs % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

def generate_kinetic_events(word_list, style_name="Default", effect_type="popup"):
    """
    Generates ASS dialogue lines for kinetic text.
    effect_type: 'popup', 'word', or 'karaoke'
    """
    events = []
    
    if effect_type == "karaoke":
        # Karaoke usually pairs words into groups or lines. 
        # For simple word-by-word highlight within a block:
        # We group words that are close together into lines of ~3 words
        chunks = []
        current_chunk = []
        for w in word_list:
            current_chunk.append(w)
            if len(current_chunk) >= 3:
                chunks.append(current_chunk)
                current_chunk = []
        if current_chunk:
            chunks.append(current_chunk)
            
        for chunk in chunks:
            st = format_ass_time(chunk[0]["start"])
            et = format_ass_time(chunk[-1]["end"])
            
            elements = []
            for w in chunk:
                dur_cs = int(round((w["end"] - w["start"]) * 100))
                # Ensure duration is at least 1cs
                dur_cs = max(1, dur_cs)
                elements.append(f"{{\\kf{dur_cs}}}{w['text'].upper().strip()} ")
            
            text = "".join(elements).strip()
            events.append(f"Dialogue: 0,{st},{et},{style_name},,0,0,0,,{text}")
            
    elif effect_type == "popup":
        for w in word_list:
            st = format_ass_time(w["start"])
            et = format_ass_time(w["end"])
            # Popup effect using \t (transform) and \fscx (font scale x) / \fscy (font scale y)
            text = f"{{\\fscx80\\fscy80\\t(0,100,\\fscx110\\fscy110)\\t(100,200,\\fscx100\\fscy100)}}{w['text'].upper()}"
            events.append(f"Dialogue: 1,{st},{et},{style_name},,0,0,0,,{text}")
            
    else: # 'word' - word by word tracking without animation
        for w in word_list:
            st = format_ass_time(w["start"])
            et = format_ass_time(w["end"])
            events.append(f"Dialogue: 1,{st},{et},{style_name},,0,0,0,,{w['text'].upper()}")
            
    return events
