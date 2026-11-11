# Original flat character icons in the style of the "classic" profile icons (bold colours, big simple faces, square).
# Every figure is drawn from basic shapes here; nothing is copied from existing artwork.

def eyes_dots(y=118, dx=34, r=11, c="#1b1b22"):
    return f'<circle cx="{128-dx}" cy="{y}" r="{r}" fill="{c}"/><circle cx="{128+dx}" cy="{y}" r="{r}" fill="{c}"/>'

def eyes_big(y=116, dx=36, c="#1b1b22", iris="#1b1b22"):
    return (f'<circle cx="{128-dx}" cy="{y}" r="24" fill="#fff"/><circle cx="{128+dx}" cy="{y}" r="24" fill="#fff"/>'
            f'<circle cx="{128-dx+5}" cy="{y+3}" r="12" fill="{iris}"/><circle cx="{128+dx+5}" cy="{y+3}" r="12" fill="{iris}"/>'
            f'<circle cx="{128-dx+9}" cy="{y-2}" r="4" fill="#fff"/><circle cx="{128+dx+9}" cy="{y-2}" r="4" fill="#fff"/>')

def brows_angry(y=92, c="#1b1b22"):
    return (f'<path d="M64 {y-8} L112 {y+8}" stroke="{c}" stroke-width="12" stroke-linecap="round"/>'
            f'<path d="M192 {y-8} L144 {y+8}" stroke="{c}" stroke-width="12" stroke-linecap="round"/>')

def eyes_happy(y=118, c="#1b1b22"):
    return (f'<path d="M78 {y} q16 -18 32 0" fill="none" stroke="{c}" stroke-width="9" stroke-linecap="round"/>'
            f'<path d="M146 {y} q16 -18 32 0" fill="none" stroke="{c}" stroke-width="9" stroke-linecap="round"/>')

def eyes_sleepy(y=118, c="#1b1b22", lid="#e8b923"):
    return (f'<circle cx="94" cy="{y}" r="22" fill="#fff"/><circle cx="162" cy="{y}" r="22" fill="#fff"/>'
            f'<circle cx="94" cy="{y+6}" r="9" fill="{c}"/><circle cx="162" cy="{y+6}" r="9" fill="{c}"/>'
            f'<path d="M70 {y} a24 24 0 0 1 48 0z" fill="{lid}"/><path d="M138 {y} a24 24 0 0 1 48 0z" fill="{lid}"/>')

def mouth_smile(y=172, w=40, c="#1b1b22", sw=9):
    return f'<path d="M{128-w} {y} q{w} {w*0.75} {2*w} 0" fill="none" stroke="{c}" stroke-width="{sw}" stroke-linecap="round"/>'

def mouth_open(y=168, c="#7a1c2c"):
    return f'<path d="M100 {y} q28 44 56 0z" fill="{c}"/><path d="M110 {y+14} q18 14 36 0" fill="#ff7b9c"/>'

def mouth_flat(y=176, w=26, c="#1b1b22"):
    return f'<path d="M{128-w} {y} h{2*w}" stroke="{c}" stroke-width="9" stroke-linecap="round"/>'

def mouth_grin(y=166):
    return f'<path d="M84 {y} q44 50 88 0z" fill="#fff" stroke="#1b1b22" stroke-width="6"/><path d="M84 {y} q44 14 88 0" fill="none" stroke="#1b1b22" stroke-width="4"/>'

def face(c, r=104, y=136):
    return f'<circle cx="128" cy="{y}" r="{r}" fill="{c}"/>'

def svg(bg, body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256"><rect width="256" height="256" fill="{bg}"/>{body}</svg>'


F = {}
# 1 masked hero
F["maskenheld"] = svg("#6c3fc5", face("#f2c19c") + '<path d="M0 0h256v70q-60 -20 -128 4q-68 -24 -128 -4z" fill="#ffd23f"/>'
    '<path d="M40 104q88 -26 176 0l-6 34q-82 -18 -164 0z" fill="#1b1b22"/><ellipse cx="94" cy="120" rx="15" ry="9" fill="#fff"/><ellipse cx="162" cy="120" rx="15" ry="9" fill="#fff"/>'
    + '<path d="M104 182q24 14 48 0q-24 -8 -48 0z" fill="#d7263d"/>')
# 2 the boss: sunglasses + moustache
F["boss"] = svg("#3a6f7d", face("#f4c542", 110) + '<rect x="56" y="96" width="62" height="34" rx="10" fill="#1b1b22"/><rect x="138" y="96" width="62" height="34" rx="10" fill="#1b1b22"/>'
    '<rect x="112" y="104" width="32" height="8" fill="#1b1b22"/><path d="M78 168q50 -28 100 0q-20 22 -50 6q-30 16 -50 -6z" fill="#1b1b22"/><path d="M60 82q34 -16 60 -2M196 82q-34 -16 -60 -2" stroke="#1b1b22" stroke-width="10" stroke-linecap="round" fill="none"/>')
# 3 penguin
F["pinguin"] = svg("#5b2fb8", face("#1b1b22", 112, 140) + '<path d="M128 70q60 0 74 70q-8 80 -74 82q-66 -2 -74 -82q14 -70 74 -70z" fill="#fff"/>'
    + eyes_dots(124, 30, 12) + '<path d="M106 150h44l-22 24z" fill="#ff9f1c"/>')
# 4 grumpy bird
F["grummel"] = svg("#c81d25", face("#e63946", 118, 140) + brows_angry(98) + eyes_dots(124, 34, 10) + '<path d="M96 146h64l-32 36z" fill="#ffc300"/><path d="M96 146h64l-32 12z" fill="#e0a800"/>')
# 5 kawaii
F["kawaii"] = svg("#ff5fa2", face("#fff4f8", 110) + eyes_happy(122) + mouth_open(160) + '<ellipse cx="70" cy="150" rx="16" ry="10" fill="#ffb3cf"/><ellipse cx="186" cy="150" rx="16" ry="10" fill="#ffb3cf"/>')
# 6 chicken
F["huhn"] = svg("#f6b93b", '<path d="M96 52q12 -26 24 0q12 -26 24 0q12 -26 24 0v24h-72z" fill="#e63946"/>' + face("#ffd166", 106, 144) + eyes_sleepy(126, lid="#ffd166")
    + '<path d="M104 160h48l-24 22z" fill="#f77f00"/><path d="M122 182q6 26 14 0z" fill="#e63946"/>')
# 7 pirate with eye patch
F["piratin"] = svg("#f1f1f1", face("#4ea8de", 108) + '<path d="M18 92q110 -40 220 0" stroke="#1b1b22" stroke-width="8" fill="none"/>'
    '<path d="M40 64q88 -70 176 0q-88 20 -176 0z" fill="#fff"/><path d="M40 64q88 20 176 0" stroke="#1b1b22" stroke-width="5" fill="none"/>'
    '<circle cx="94" cy="120" r="20" fill="#1b1b22"/><ellipse cx="162" cy="120" rx="18" ry="12" fill="#fff"/><circle cx="164" cy="121" r="7" fill="#1b1b22"/><path d="M104 176q24 12 48 0q-24 -10 -48 0z" fill="#d7263d"/>')
# 8 robot
F["roboter"] = svg("#2b9eb3", '<rect x="120" y="22" width="16" height="40" fill="#adb5bd"/><circle cx="128" cy="22" r="14" fill="#ff006e"/>'
    '<rect x="40" y="58" width="176" height="170" rx="30" fill="#ced4da"/><rect x="62" y="92" width="52" height="44" rx="8" fill="#1b1b22"/><rect x="142" y="92" width="52" height="44" rx="8" fill="#1b1b22"/>'
    '<rect x="76" y="104" width="22" height="20" fill="#00f5d4"/><rect x="156" y="104" width="22" height="20" fill="#00f5d4"/><rect x="78" y="166" width="100" height="30" rx="6" fill="#495057"/>'
    + "".join(f'<rect x="{86+i*18}" y="166" width="6" height="30" fill="#ced4da"/>' for i in range(5)))
# 9 ninja
F["ninja"] = svg("#d62828", face("#1b1b22", 112) + '<rect x="30" y="96" width="196" height="50" rx="24" fill="#f2c19c"/>' + brows_angry(104)
    + eyes_dots(124, 34, 9) + '<path d="M18 84h220v14h-220z" fill="#d62828"/><path d="M210 90l36 -20l-8 30z" fill="#d62828"/>')
# 10 astronaut
F["astronautin"] = svg("#1d3557", face("#f1faee", 114) + '<circle cx="128" cy="134" r="78" fill="#457b9d"/><circle cx="128" cy="140" r="58" fill="#f2c19c"/>'
    + eyes_dots(132, 22, 8) + mouth_smile(160, 18, sw=6) + '<path d="M86 100q42 -40 84 0q-20 -12 -42 -12q-22 0 -42 12z" fill="#6d3b1f"/><path d="M78 96q20 -24 56 -30" stroke="#fff" stroke-width="10" stroke-linecap="round" fill="none" opacity=".55"/>')
# 11 alien
F["alien"] = svg("#2a1a5e", '<path d="M88 52l-24 -34M168 52l24 -34" stroke="#80ed99" stroke-width="8" stroke-linecap="round"/><circle cx="64" cy="18" r="10" fill="#ff006e"/><circle cx="192" cy="18" r="10" fill="#ff006e"/>'
    '<path d="M128 46q96 0 96 92q0 56 -96 104q-96 -48 -96 -104q0 -92 96 -92z" fill="#80ed99"/>'
    '<ellipse cx="86" cy="130" rx="30" ry="20" fill="#1b1b22" transform="rotate(20 86 130)"/><ellipse cx="170" cy="130" rx="30" ry="20" fill="#1b1b22" transform="rotate(-20 170 130)"/>' + mouth_smile(186, 16, sw=6))
# 12 vampire
F["vampir"] = svg("#5a189a", face("#e9ecef", 106, 144) + '<path d="M22 120q8 -96 106 -96q98 0 106 96l-32 -40l-74 26l-74 -26z" fill="#1b1b22"/>'
    + eyes_dots(132, 32, 10, "#9d0208") + '<path d="M96 180q32 18 64 0" stroke="#1b1b22" stroke-width="7" fill="none" stroke-linecap="round"/><path d="M106 182l8 18l8 -16zM134 184l8 16l8 -18z" fill="#fff"/>')
# 13 zombie
F["zombie"] = svg("#606c38", face("#a7c957", 108) + '<path d="M80 108l28 24M108 108l-28 24" stroke="#1b1b22" stroke-width="9" stroke-linecap="round"/><circle cx="164" cy="120" r="16" fill="#fff"/><circle cx="166" cy="124" r="6" fill="#1b1b22"/>'
    '<path d="M88 176h80" stroke="#1b1b22" stroke-width="7"/>' + "".join(f'<path d="M{98+i*16} 166v20" stroke="#1b1b22" stroke-width="5"/>' for i in range(5)) + '<path d="M40 70l40 20" stroke="#6a994e" stroke-width="10"/>')
# 14 king
F["koenig"] = svg("#f77f00", face("#f2c19c", 98, 140) + '<path d="M60 74l12 -48l28 30l28 -38l28 38l28 -30l12 48z" fill="#ffd60a" stroke="#c9a227" stroke-width="4"/>'
    '<circle cx="128" cy="44" r="7" fill="#d62828"/>' + eyes_dots(124, 30, 9) + '<path d="M44 150q20 100 84 100q64 0 84 -100q-34 34 -84 30q-50 4 -84 -30z" fill="#e6e6e6"/>' + '<path d="M104 172q24 10 48 0" stroke="#1b1b22" stroke-width="6" fill="none"/>')
# 15 cat
F["katze"] = svg("#ff8500", '<path d="M40 30l40 70l-50 10zM216 30l-40 70l50 10z" fill="#ffb703"/>' + face("#ffb703", 104, 146) + eyes_big(130, 36, iris="#2d6a4f")
    + '<path d="M116 160h24l-12 12z" fill="#ff006e"/><path d="M128 172q-10 14 -22 6M128 172q10 14 22 6" stroke="#1b1b22" stroke-width="5" fill="none"/>'
    '<path d="M30 160h56M30 176h56M226 160h-56M226 176h-56" stroke="#1b1b22" stroke-width="3"/>')
# 16 bear
F["baer"] = svg("#6f4518", '<circle cx="60" cy="62" r="34" fill="#a47148"/><circle cx="196" cy="62" r="34" fill="#a47148"/><circle cx="60" cy="62" r="16" fill="#e6b8a2"/><circle cx="196" cy="62" r="16" fill="#e6b8a2"/>'
    + face("#a47148", 104, 146) + eyes_dots(128, 34, 10) + '<ellipse cx="128" cy="170" rx="38" ry="28" fill="#e6b8a2"/><ellipse cx="128" cy="160" rx="14" ry="10" fill="#1b1b22"/>' + mouth_smile(180, 14, sw=5))
# 17 little devil
F["teufelchen"] = svg("#3c096c", '<path d="M54 74q-10 -50 30 -60q-14 30 6 52zM202 74q10 -50 -30 -60q14 30 -6 52z" fill="#fff3b0"/>' + face("#e5383b", 106, 144)
    + brows_angry(104, "#660708") + eyes_dots(128, 34, 10) + mouth_grin(164))
# 18 ghost
F["geist"] = svg("#1e3a8a", '<path d="M48 240v-124q0 -86 80 -86t80 86v124l-20 -18l-20 18l-20 -18l-20 18l-20 -18l-20 18l-20 -18z" fill="#f8f9fa"/>'
    '<ellipse cx="100" cy="116" rx="13" ry="18" fill="#1b1b22"/><ellipse cx="156" cy="116" rx="13" ry="18" fill="#1b1b22"/><ellipse cx="128" cy="168" rx="16" ry="20" fill="#1b1b22"/>')
# 19 clown
F["clown"] = svg("#0096c7", '<circle cx="40" cy="96" r="40" fill="#ff006e"/><circle cx="216" cy="96" r="40" fill="#ff006e"/><circle cx="56" cy="60" r="30" fill="#ffbe0b"/><circle cx="200" cy="60" r="30" fill="#ffbe0b"/>'
    + face("#fff", 100, 144) + '<path d="M80 110l14 -24l14 24M148 110l14 -24l14 24" stroke="#3a86ff" stroke-width="7" fill="none"/>' + eyes_dots(124, 34, 8)
    + '<circle cx="128" cy="148" r="18" fill="#e5383b"/><path d="M80 172q48 50 96 0" stroke="#e5383b" stroke-width="12" fill="none" stroke-linecap="round"/>')
# 20 viking
F["wikinger"] = svg("#2b2d42", '<path d="M44 96q-36 -30 -20 -76q16 34 52 50zM212 96q36 -30 20 -76q-16 34 -52 50z" fill="#f1faee"/>'
    '<path d="M40 112q0 -80 88 -80t88 80z" fill="#8d99ae"/><rect x="120" y="32" width="16" height="80" fill="#6c757d"/>' + face("#f2c19c", 86, 150)
    + '<path d="M40 112h176v16h-176z" fill="#6c757d"/>' + eyes_dots(144, 30, 9) + '<path d="M50 162q10 96 78 96q68 0 78 -96q-30 26 -78 22q-48 4 -78 -22z" fill="#d9480f"/><path d="M98 176q30 -16 60 0" stroke="#a63a0b" stroke-width="10" fill="none" stroke-linecap="round"/>')
# 21 detective
F["detektiv"] = svg("#7f5539", face("#f2c19c", 100, 150) + '<path d="M26 104q102 -24 204 0l-6 12q-96 -16 -192 0z" fill="#3d2b1f"/><path d="M60 104q8 -80 68 -80t68 80z" fill="#5e412f"/><path d="M60 92h136v12h-136z" fill="#1b1b22"/>'
    + '<circle cx="94" cy="138" r="9" fill="#1b1b22"/><circle cx="164" cy="138" r="22" fill="none" stroke="#c9a227" stroke-width="6"/><circle cx="164" cy="138" r="9" fill="#1b1b22"/><path d="M186 144q20 30 10 70" stroke="#c9a227" stroke-width="3" fill="none"/>'
    '<path d="M82 178q46 -26 92 0q-20 18 -46 4q-26 14 -46 -4z" fill="#3d2b1f"/>')
# 22 diver
F["taucherin"] = svg("#00b4d8", face("#f2c19c", 104) + '<rect x="40" y="94" width="176" height="62" rx="30" fill="#ffd60a"/><rect x="54" y="104" width="68" height="42" rx="16" fill="#90e0ef"/><rect x="134" y="104" width="68" height="42" rx="16" fill="#90e0ef"/>'
    + eyes_dots(126, 40, 8) + '<path d="M196 150v-110h18v110" fill="#ff6d00"/><path d="M140 186h66" stroke="#ff6d00" stroke-width="16" stroke-linecap="round"/>' + mouth_flat(186, 14))
# 23 punk
F["punk"] = svg("#212529", '<path d="M100 74l8 -64l14 50l10 -56l12 54l12 -50l4 66z" fill="#ff006e"/>' + face("#f2c19c", 98, 150)
    + eyes_dots(140, 32, 9) + '<path d="M78 120l28 8M178 120l-28 8" stroke="#1b1b22" stroke-width="8" stroke-linecap="round"/><circle cx="168" cy="176" r="6" fill="none" stroke="#adb5bd" stroke-width="4"/>' + mouth_smile(176, 22, sw=7)
    + '<circle cx="36" cy="160" r="8" fill="none" stroke="#adb5bd" stroke-width="5"/>')
# 24 granny
F["oma"] = svg("#c77dff", '<circle cx="128" cy="40" r="30" fill="#dee2e6"/>' + face("#f8d5c2", 100, 150) + '<path d="M28 150q0 -110 100 -110t100 110q-30 -60 -100 -60t-100 60z" fill="#dee2e6"/>'
    '<circle cx="94" cy="140" r="22" fill="#fff" stroke="#6c4ab6" stroke-width="6"/><circle cx="162" cy="140" r="22" fill="#fff" stroke="#6c4ab6" stroke-width="6"/><path d="M116 140h24" stroke="#6c4ab6" stroke-width="6"/>'
    + eyes_dots(142, 34, 7) + mouth_smile(184, 24, sw=7) + '<ellipse cx="72" cy="176" rx="14" ry="8" fill="#ffadad"/><ellipse cx="184" cy="176" rx="14" ry="8" fill="#ffadad"/>')
# 25 cyborg
F["cyborg"] = svg("#14213d", face("#f2c19c", 106) + '<path d="M128 30a106 106 0 0 1 0 212z" fill="#8d99ae"/><path d="M128 30v212" stroke="#495057" stroke-width="5"/>'
    '<circle cx="94" cy="122" r="11" fill="#1b1b22"/><circle cx="164" cy="122" r="22" fill="#1b1b22"/><circle cx="164" cy="122" r="11" fill="#ff1744"/>'
    '<path d="M150 80h50M150 170h46M190 80v90" stroke="#495057" stroke-width="5" fill="none"/>' + mouth_flat(178, 30))
# 26 frog
F["frosch"] = svg("#38b000", '<circle cx="82" cy="78" r="38" fill="#70e000"/><circle cx="174" cy="78" r="38" fill="#70e000"/>' + face("#70e000", 106, 150)
    + '<circle cx="82" cy="78" r="22" fill="#fff"/><circle cx="174" cy="78" r="22" fill="#fff"/><circle cx="86" cy="82" r="11" fill="#1b1b22"/><circle cx="170" cy="82" r="11" fill="#1b1b22"/>'
    + mouth_smile(160, 58, sw=8) + '<ellipse cx="62" cy="150" rx="14" ry="8" fill="#ff8fab"/><ellipse cx="194" cy="150" rx="14" ry="8" fill="#ff8fab"/>')
# 27 cyclops monster
F["monster"] = svg("#4361ee", '<path d="M70 50l-10 -40l34 26zM186 50l10 -40l-34 26z" fill="#ffd166"/>' + face("#7209b7", 110, 144) + '<circle cx="128" cy="116" r="40" fill="#fff"/><circle cx="134" cy="122" r="20" fill="#1b1b22"/><circle cx="140" cy="114" r="6" fill="#fff"/>'
    '<path d="M74 178q54 40 108 0z" fill="#1b1b22"/><path d="M86 180l10 16l10 -14zM150 182l10 14l10 -16z" fill="#fff"/>')
# 28 knight
F["ritter"] = svg("#9d0208", '<path d="M128 16q28 22 20 46h-40q-8 -24 20 -46z" fill="#ffba08"/>' + '<path d="M40 248v-130q0 -76 88 -76t88 76v130z" fill="#adb5bd"/>'
    '<path d="M60 112h136v26h-136z" fill="#1b1b22"/>' + "".join(f'<rect x="{76+i*22}" y="150" width="10" height="34" rx="4" fill="#495057"/>' for i in range(5)) + '<path d="M128 42v206" stroke="#868e96" stroke-width="6"/>')
# 29 princess
F["prinzessin"] = svg("#ff70a6", '<path d="M24 250q-6 -150 104 -196q110 46 104 196z" fill="#7b2cbf"/>' + face("#f8d5c2", 92, 150) + '<path d="M84 64l12 -30l16 22l16 -30l16 30l16 -22l12 30z" fill="#ffd60a"/><circle cx="128" cy="40" r="6" fill="#4cc9f0"/>'
    + '<path d="M42 130q20 -76 86 -76q66 0 86 76q-30 -40 -86 -40q-56 0 -86 40z" fill="#7b2cbf"/>' + eyes_big(144, 30, iris="#3a0ca3") + '<path d="M110 186q18 12 36 0" stroke="#d6336c" stroke-width="7" fill="none" stroke-linecap="round"/>')
# 30 wizard
F["zauberer"] = svg("#3a0ca3", '<path d="M128 4l64 104h-128z" fill="#4361ee"/><path d="M128 4l64 104h-128z" fill="none"/><circle cx="118" cy="56" r="6" fill="#ffd60a"/><circle cx="144" cy="84" r="5" fill="#ffd60a"/>'
    + '<path d="M40 108h176v16h-176z" fill="#4361ee"/>' + face("#f2c19c", 82, 166) + eyes_dots(156, 28, 8) + '<path d="M58 176q0 82 70 82q70 0 70 -82q-26 22 -70 22q-44 0 -70 -22z" fill="#f8f9fa"/>'
    '<path d="M92 132l26 8M164 132l-26 8" stroke="#f8f9fa" stroke-width="10" stroke-linecap="round"/>')

if __name__ == "__main__":
    import json, sys
    json.dump(F, open(sys.argv[1], "w"))
    print(len(F))
