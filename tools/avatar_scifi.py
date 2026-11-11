# Original sci-fi genre figures (robots, space knights, aliens ...) for the profile picture picker.
# Genre motifs only: none of them is drawn after an existing character, helmet or costume.
import json
import sys

from avatar_figures import eyes_dots, face, mouth_flat, mouth_smile, svg

S = {}
# 1 combat robot: boxy head, one visor slit, shoulder plates
S["kampfroboter"] = svg("#1d3557", '<path d="M18 256v-40q0 -30 40 -38h140q40 8 40 38v40z" fill="#e63946"/>'
    '<path d="M60 40h136l20 30v100l-24 26h-128l-24 -26v-100z" fill="#adb5bd"/><path d="M60 40h136l20 30h-176z" fill="#ced4da"/>'
    '<rect x="62" y="96" width="132" height="30" rx="8" fill="#0b132b"/><rect x="74" y="104" width="108" height="14" rx="6" fill="#4cc9f0"/>'
    '<rect x="96" y="148" width="64" height="28" rx="4" fill="#495057"/>' + "".join(f'<rect x="{104+i*14}" y="152" width="6" height="20" fill="#adb5bd"/>' for i in range(4))
    + '<rect x="120" y="18" width="16" height="24" fill="#495057"/><circle cx="128" cy="16" r="8" fill="#ffd60a"/>')
# 2 space knight: open helmet, glowing blade
S["weltraumritterin"] = svg("#240046", '<path d="M196 20l-120 220" stroke="#80ffdb" stroke-width="16" stroke-linecap="round" opacity=".35"/>'
    '<path d="M196 20l-120 220" stroke="#e0fff6" stroke-width="6" stroke-linecap="round"/>'
    '<path d="M48 250v-110q0 -96 80 -96t80 96v110z" fill="#e9ecef"/><path d="M128 44v206" stroke="#ced4da" stroke-width="5"/>'
    + face("#c68b59", 52, 146) + eyes_dots(140, 20, 7) + mouth_smile(162, 12, sw=5) + '<path d="M76 100q52 -26 104 0" stroke="#7b2cbf" stroke-width="10" fill="none"/>')
# 3 bounty hunter: round dome helmet, oval orange visor (no T-visor)
S["kopfgeldjaeger"] = svg("#6b705c", '<path d="M30 256q0 -60 98 -64q98 4 98 64z" fill="#3a3a3a"/>'
    '<circle cx="128" cy="118" r="92" fill="#a5a58d"/><ellipse cx="128" cy="124" rx="70" ry="38" fill="#ff7b00"/><ellipse cx="108" cy="112" rx="26" ry="10" fill="#ffd8a8" opacity=".7"/>'
    '<path d="M40 100h-14v60h14M216 100h14v60h-14" fill="#585b4c"/><path d="M60 52l20 22M200 70l-28 12" stroke="#585b4c" stroke-width="5"/>'
    '<path d="M222 104v-70" stroke="#3a3a3a" stroke-width="4"/><circle cx="222" cy="32" r="5" fill="#e63946"/>')
# 4 android: silver face with circuit lines
S["androidin"] = svg("#023e8a", face("#dee2e6", 104) + '<path d="M60 70h40v30h30M196 160h-40v26h-24M74 180h30" stroke="#48cae4" stroke-width="4" fill="none"/>'
    '<circle cx="130" cy="100" r="5" fill="#48cae4"/><circle cx="132" cy="186" r="5" fill="#48cae4"/>'
    '<ellipse cx="94" cy="128" rx="18" ry="10" fill="#0b132b"/><ellipse cx="162" cy="128" rx="18" ry="10" fill="#0b132b"/><ellipse cx="94" cy="128" rx="9" ry="5" fill="#90e0ef"/><ellipse cx="162" cy="128" rx="9" ry="5" fill="#90e0ef"/>'
    + mouth_flat(170, 22, "#6c757d") + '<path d="M40 110q0 -86 88 -86q88 0 88 86q-30 -50 -88 -50q-58 0 -88 50z" fill="#adb5bd"/>')
# 5 space pilot: helmet, goggles up, headset
S["raumpilotin"] = svg("#ff6d00", '<path d="M30 160q0 -128 98 -128q98 0 98 128z" fill="#f8f9fa"/>' + face("#8d5524", 78, 160)
    + '<rect x="56" y="74" width="144" height="36" rx="18" fill="#343a40"/><circle cx="96" cy="92" r="14" fill="#90e0ef"/><circle cx="160" cy="92" r="14" fill="#90e0ef"/>'
    + eyes_dots(152, 26, 8) + mouth_smile(186, 18, sw=6) + '<path d="M210 150q8 50 -40 70" stroke="#343a40" stroke-width="6" fill="none"/><circle cx="168" cy="220" r="8" fill="#343a40"/>'
    '<rect x="38" y="130" width="22" height="44" rx="8" fill="#e63946"/><rect x="196" y="130" width="22" height="44" rx="8" fill="#e63946"/>')
# 6 alien trader: big blue head, ear fins, scanner lens
S["haendler"] = svg("#ffb703", '<path d="M40 100l-32 -30l18 70zM216 100l32 -30l-18 70z" fill="#4895ef"/>'
    '<path d="M128 26q92 0 92 96q0 70 -92 120q-92 -50 -92 -120q0 -96 92 -96z" fill="#4895ef"/>'
    '<circle cx="96" cy="124" r="16" fill="#fff"/><circle cx="96" cy="126" r="7" fill="#1b1b22"/><circle cx="162" cy="124" r="24" fill="#ffd60a" stroke="#6c757d" stroke-width="6"/><circle cx="162" cy="124" r="8" fill="#1b1b22"/>'
    '<path d="M186 124h30" stroke="#6c757d" stroke-width="5"/>' + mouth_smile(180, 22, "#1b1b22", 6) + '<path d="M110 66q18 -12 36 0" stroke="#3a6ea5" stroke-width="6" fill="none"/>')
# 7 mech pilot: helmet with green HUD visor
S["mechpilot"] = svg("#2b2d42", '<path d="M36 250v-120q0 -94 92 -94t92 94v120z" fill="#ef233c"/><path d="M60 90h136v70q-68 22 -136 0z" fill="#06d6a0" opacity=".9"/>'
    '<path d="M72 104h40M72 118h24M150 140h34" stroke="#073b4c" stroke-width="4"/><circle cx="168" cy="110" r="10" fill="none" stroke="#073b4c" stroke-width="4"/>'
    '<path d="M36 180h184v20h-184z" fill="#8d99ae"/><rect x="118" y="20" width="20" height="30" rx="4" fill="#8d99ae"/>')
# 8 shadow lord: hood, glowing red eyes (no mask, no helmet)
S["schattenlord"] = svg("#10002b", '<path d="M20 256q8 -150 108 -210q100 60 108 210z" fill="#240046"/><path d="M60 256q4 -120 68 -160q64 40 68 160z" fill="#000"/>'
    '<ellipse cx="104" cy="150" rx="14" ry="6" fill="#ff0a54"/><ellipse cx="152" cy="150" rx="14" ry="6" fill="#ff0a54"/>'
    '<ellipse cx="104" cy="150" rx="26" ry="14" fill="#ff0a54" opacity=".25"/><ellipse cx="152" cy="150" rx="26" ry="14" fill="#ff0a54" opacity=".25"/>')
# 9 space pirate: cyber eye, bandana, scar
S["weltraumpirat"] = svg("#3c096c", face("#c68b59", 102) + '<path d="M26 104q102 -60 204 0v-20q-102 -70 -204 0z" fill="#e63946"/><circle cx="208" cy="92" r="10" fill="#e63946"/>'
    '<circle cx="94" cy="128" r="10" fill="#1b1b22"/><rect x="138" y="108" width="50" height="38" rx="10" fill="#495057"/><circle cx="163" cy="127" r="11" fill="#ff006e"/>'
    '<path d="M70 150l20 34" stroke="#8a5a3c" stroke-width="5"/><path d="M98 182q30 -12 60 0" stroke="#1b1b22" stroke-width="7" fill="none" stroke-linecap="round"/>'
    '<path d="M86 200q42 30 84 0q-6 34 -42 40q-36 -6 -42 -40z" fill="#1b1b22"/>')
# 10 space cadet: cap with star
S["kadett"] = svg("#0077b6", face("#f2c19c", 100, 146) + '<path d="M40 104q0 -76 88 -76t88 76z" fill="#023e8a"/><path d="M30 104h196v16h-196z" fill="#03045e"/>'
    '<path d="M128 46l8 16l18 2l-13 12l4 18l-17 -9l-17 9l4 -18l-13 -12l18 -2z" fill="#ffd60a"/>' + eyes_dots(144, 30, 9) + mouth_smile(176, 26, sw=7))
# 11 tiny alien in a saucer
S["ufo"] = svg("#14213d", '<circle cx="40" cy="40" r="3" fill="#fff"/><circle cx="210" cy="60" r="2" fill="#fff"/><circle cx="190" cy="220" r="3" fill="#fff"/>'
    '<ellipse cx="128" cy="116" rx="62" ry="62" fill="#a8dadc" opacity=".55"/><circle cx="128" cy="124" r="40" fill="#80ed99"/><ellipse cx="114" cy="116" rx="9" ry="13" fill="#1b1b22"/><ellipse cx="142" cy="116" rx="9" ry="13" fill="#1b1b22"/>'
    '<ellipse cx="128" cy="168" rx="112" ry="34" fill="#adb5bd"/><ellipse cx="128" cy="160" rx="112" ry="20" fill="#ced4da"/>'
    + "".join(f'<circle cx="{48+i*40}" cy="176" r="7" fill="#ffd60a"/>' for i in range(5)))
# 12 cyber ninja: mask with neon visor
S["cyberninja"] = svg("#0b090a", face("#212529", 108) + '<path d="M36 112h184l-10 36h-164z" fill="#f72585"/><path d="M50 124h156" stroke="#fff" stroke-width="4" opacity=".7"/>'
    '<path d="M60 176h136" stroke="#495057" stroke-width="6"/><path d="M70 196h116" stroke="#495057" stroke-width="6"/><path d="M198 62l40 -30" stroke="#f72585" stroke-width="10" stroke-linecap="round"/>')
# 13 robot dog
S["roboterhund"] = svg("#ffd166", '<path d="M38 60l40 50l-56 20zM218 60l-40 50l56 20z" fill="#495057"/>'
    '<rect x="44" y="70" width="168" height="150" rx="40" fill="#adb5bd"/><rect x="84" y="150" width="88" height="56" rx="24" fill="#ced4da"/>'
    '<circle cx="96" cy="124" r="16" fill="#1b1b22"/><circle cx="160" cy="124" r="16" fill="#1b1b22"/><circle cx="100" cy="120" r="6" fill="#06d6a0"/><circle cx="164" cy="120" r="6" fill="#06d6a0"/>'
    '<ellipse cx="128" cy="164" rx="14" ry="10" fill="#1b1b22"/><path d="M116 190q12 10 24 0" stroke="#1b1b22" stroke-width="5" fill="none"/><path d="M120 196h16v18q-8 6 -16 0z" fill="#ff6b6b"/>')
# 14 star wanderer: astronaut with a starry visor
S["sternenwanderer"] = svg("#5a189a", '<circle cx="128" cy="128" r="104" fill="#e9ecef"/><circle cx="128" cy="132" r="76" fill="#10002b"/>'
    '<path d="M70 150q60 -60 120 -20" stroke="#c77dff" stroke-width="10" fill="none" opacity=".6"/>'
    + "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#fff"/>' for x, y, r in [(96, 104, 3), (150, 96, 4), (170, 150, 3), (110, 170, 2), (132, 132, 5), (84, 140, 2)])
    + '<path d="M70 92q30 -30 70 -30" stroke="#fff" stroke-width="8" stroke-linecap="round" fill="none" opacity=".5"/><rect x="198" y="120" width="20" height="34" rx="6" fill="#adb5bd"/>')
# 15 insectoid: compound eyes, mandibles
S["insektoid"] = svg("#2d6a4f", '<path d="M96 52q-30 -40 -60 -36M160 52q30 -40 60 -36" stroke="#1b4332" stroke-width="7" fill="none" stroke-linecap="round"/>'
    '<path d="M128 40q84 0 84 92q0 64 -84 104q-84 -40 -84 -104q0 -92 84 -92z" fill="#95d5b2"/>'
    '<ellipse cx="92" cy="118" rx="30" ry="36" fill="#7b2cbf"/><ellipse cx="164" cy="118" rx="30" ry="36" fill="#7b2cbf"/>'
    + "".join(f'<circle cx="{cx+dx}" cy="{108+dy}" r="5" fill="#c77dff"/>' for cx in (92, 164) for dx, dy in [(-10, -8), (6, -12), (-4, 8), (12, 6)])
    + '<path d="M108 196q-16 14 -6 30M148 196q16 14 6 30" stroke="#1b4332" stroke-width="8" fill="none" stroke-linecap="round"/>')
# 16 guardian drone: round body, one big eye, rotors
S["drohne"] = svg("#e9c46a", '<path d="M20 50h70M166 50h70" stroke="#264653" stroke-width="8" stroke-linecap="round"/><path d="M56 50v30M200 50v30" stroke="#264653" stroke-width="8"/>'
    '<circle cx="128" cy="140" r="90" fill="#264653"/><circle cx="128" cy="140" r="54" fill="#e76f51"/><circle cx="128" cy="140" r="30" fill="#1b1b22"/><circle cx="140" cy="128" r="10" fill="#fff"/>'
    '<path d="M44 140h-24M212 140h24" stroke="#2a9d8f" stroke-width="10" stroke-linecap="round"/>')

if __name__ == "__main__":
    json.dump(S, open(sys.argv[1], "w"))
    print(len(S))
