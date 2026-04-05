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

def get_ass_alignment(vertical, horizontal):
    """
    Maps vertical (top, middle, bottom) and horizontal (left, center, right)
    to ASS alignment codes (1-9).
    """
    try:
        if not vertical or not isinstance(vertical, str):
            vertical = "bottom"
        if not horizontal or not isinstance(horizontal, str):
            horizontal = "center"
            
        v_map = {"top": 7, "middle": 4, "bottom": 1}
        h_map = {"left": 0, "center": 1, "right": 2}
        
        base = v_map.get(vertical.lower(), 1)
        offset = h_map.get(horizontal.lower(), 1)
        return base + offset
    except Exception:
        return 2  # Default to Bottom-Center if anything goes wrong

def generate_ass_header(style_config, style_name="Default"):
    """
    Generates the ASS file header and styles based on theme config.
    """
    # Subtitle Style
    subtitle_font = style_config.get("subtitleFont", "Arial Black")
    subtitle_color = hex_to_ass(style_config.get("subtitleColor", "#00FFFF"))
    subtitle_bg = hex_to_ass(style_config.get("subtitleBgColor", "#000000"))
    subtitle_font_size = style_config.get("subtitleFontSize", 60)
    
    subtitle_v = style_config.get("subtitleVertical", "bottom")
    subtitle_h = style_config.get("subtitleHorizontal", "center")
    # Compatibility with old single-pos field
    if "subtitlePosition" in style_config and ("subtitleVertical" not in style_config):
        subtitle_v = style_config["subtitlePosition"]

    subtitle_alignment = get_ass_alignment(subtitle_v, subtitle_h)
    
    # MarginV adjustment based on position
    margin_v = 150
    if subtitle_v == "top": margin_v = 100
    if subtitle_v == "middle": margin_v = 0
    if subtitle_v == "bottom": margin_v = 150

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
        f"Style: {style_name},{subtitle_font},{subtitle_font_size},{subtitle_color},&H00FFFFFF,{subtitle_bg},{subtitle_bg},"
        f"1,0,0,0,100,100,0,0,1,3,1,{subtitle_alignment},50,50,{margin_v},1\n"
    )
    
    # Hook Title Style (often larger and centered)
    title_font = style_config.get("titleFont", "Arial Black")
    title_color = hex_to_ass(style_config.get("titleColor", "#800000"))
    title_bg = hex_to_ass(style_config.get("titleBgColor", "#FFFF00"))
    title_font_size = style_config.get("titleFontSize", 96)
    
    title_v = style_config.get("titleVertical", "middle")
    title_h = style_config.get("titleHorizontal", "center")
    # Compatibility with old single-pos field
    if "titlePosition" in style_config and ("titleVertical" not in style_config):
        title_v = style_config["titlePosition"]

    title_alignment = get_ass_alignment(title_v, title_h)
    
    title_margin_v = 100
    if title_v == "top": title_margin_v = 120
    if title_v == "middle": title_margin_v = 0
    if title_v == "bottom": title_margin_v = 120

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

def generate_kinetic_events(word_list, style_name="Default", effect_type="popup", style_config=None):
    """
    Generates ASS dialogue lines for kinetic text.
    effect_type: 'popup', 'word', or 'karaoke'
    """
    if not style_config: style_config = {}
    v = style_config.get("subtitleVertical", "bottom")
    h = style_config.get("subtitleHorizontal", "center")
    if "subtitlePosition" in style_config and ("subtitleVertical" not in style_config):
        v = style_config["subtitlePosition"]
    
    alignment = get_ass_alignment(v, h)
    an_tag = f"{{\\an{alignment}}}"
    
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
            
            text = f"{an_tag}{''.join(elements).strip()}"
            events.append(f"Dialogue: 0,{st},{et},{style_name},,0,0,0,,{text}")
            
    elif effect_type == "popup":
        for w in word_list:
            st = format_ass_time(w["start"])
            et = format_ass_time(w["end"])
            # Popup effect using \t (transform) and \fscx (font scale x) / \fscy (font scale y)
            text = f"{{\\an{alignment}\\fscx80\\fscy80\\t(0,100,\\fscx110\\fscy110)\\t(100,200,\\fscx100\\fscy100)}}{w['text'].upper()}"
            events.append(f"Dialogue: 1,{st},{et},{style_name},,0,0,0,,{text}")
            
    else: # 'word' - word by word tracking without animation
        for w in word_list:
            st = format_ass_time(w["start"])
            et = format_ass_time(w["end"])
            text = f"{an_tag}{w['text'].upper()}"
            events.append(f"Dialogue: 1,{st},{et},{style_name},,0,0,0,,{text}")
            
    return events
