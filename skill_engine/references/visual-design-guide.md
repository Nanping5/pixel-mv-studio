# Visual Design, Theme Catalog & Cinema-Grade Pixel Diversity Guide

Every audio track deserves its **own rich pixel-art world, color arc, and varied camera language**. Never reuse the same story, palette, or a repetitive "boxy character standing in the center of every shot" template across songs.

---

## 1. Pre-Invocation Original Theme Ideation (No Fixed Presets!)

Before executing Step 1, **autonomously ideate 4–5 distinct, contrasting original visual themes** derived directly from the current track's title, lyrics, tempo, and mood, and explicitly invite the user to pick one **or describe a custom theme**. Do **NOT** copy-paste a static theme list or reuse fixed scene templates across songs.

The stylistic dimensions below are **open creative inspiration axes** (not a fixed template menu) to help ensure high diversity across runs:

| Theme Archetype | Color Palette | Lighting & Mood | Signature Visual Motifs (Mostly Character-Free!) |
|---|---|---|---|
| **A. Midnight Gothic Fairy-Tale & Rebirth** | Deep indigo `#121426`, slate frost, crimson `#de3858`, soul cyan `#64e2ff`, ember gold | Candlelight bloom, moonlight beams, stained-glass glows, rising embers | Clockwork music-box gears & comb, Gothic cathedral clocktower, blizzard pine ridge, circling crows under blood moon, stained rose window, colossal hourglass & butterflies, blazing lotus-fire blossoms |
| **B. Eastern Poetic Landscape (新中式山水)** | Ink teal `#1a3048`, misty jade, parchment cream, vermilion seal red, warm lantern gold | Drifting mountain mist, water moon-shimmer, soft lantern bloom | Curved stone arch bridge, swaying lakeside willows, drifting lotus lanterns, bamboo forest rain, misty ink peaks, lone sampan boat, sunrise sea of clouds |
| **C. Synthwave / Cyberpunk Retro-Future** | Void violet `#120e28`, neon cyan `#3ce6f0`, hot magenta `#e848a8`, electric amber | High-contrast glow, pulsing horizon grids, rain neon reflections | Outrun sunset highway, orbital space station, rain-slicked holographic skyline, retro arcade cabinet macro, laser prism chamber, audio spectrum towers |
| **D. Epic Pure Nature & Atmospheric Vistas (100% Character-Free)** | Shifts across acts (glacier blue -> forest emerald -> storm cobalt -> rose-gold dawn) | Volumetric sunbeams, lightning flashes, aurora curtains, drifting snow/pollen | Alpine snow ridges, Ukiyo-e style storm ocean swells, deep cosmic whirlpool, sunlit moss sprout in forest grotto, aurora glacier observatory, sunrise valley meadow |
| **E. Urban Warm Nostalgia / Healing Slice-of-Life** | Low-saturation Morandi tones (dusty rose, honey gold, sky slate, warm cream) | Golden-hour sunbeams, gentle bokeh, warm window glow | Sunset coastal train interior, lighthouse picnic cliff, café dessert window, Ferris wheel over harbor, rainy study desk & vinyl turntable, summer fireworks pier |
| **F. Abstract Visual Music & Retro Arcade Lab** | High-contrast palette customized to track energy (e.g., obsidian + electric gold + coral) | Beat-locked flashes, crisp CRT scanline feel, kinetic shockwaves | Symmetrical cathedral/neon spectrum spires, kaleidoscopic pixel mandalas, vintage oscilloscope waveforms, interlocking clockwork gears, kinetic typographic cards |
| **G. Acoustic Folk / Indie Woodland** | Sage green, terracotta, pine shadow, soft butter yellow, twilight blue | Dappled canopy sunlight, fireplace warmth, floating fireflies | Cabin fireplace close-up, countryside windmill meadow, misty mountain lake, starry autumn campfire, wooden pier & drifting paper boat |
| **H. Rock / Storm Drama / Livehouse Energy** | Charcoal, crimson red, electric white, storm slate | Downbeat strobes, diagonal rain, lightning bolts | Underground livehouse amp & VU meters, rain-lashed neon alley, speeding night express train, shattering iron chains, storm-torn fog |
| **I. Cosmic Sci-Fi / Ambient Space Odyssey** | Deep starfield navy, nebula violet, starlight silver, solar flare amber | Slow breathing nebula glow, meteor streaks, orbital sunrise | Planet ring horizon, drifting derelict satellite, cockpit star-map HUD, black-hole accretion vortex, crystalline asteroid field |
| **J. Upbeat Pop / Summer Funk Arcade** | Bright turquoise, lemon yellow, coral pink, crisp cloud white | Sparkling sunlit water, crisp playful shadows | Beach boardwalk, vintage ice-cream stand, rooftop pool shimmer, skatepark ramps, roller rink neon floor, carnival fireworks |

---

## 2. Anti-Monotony & Non-Character Storytelling Rules

A major pitfall of programmatic pixel MVs is putting a simplistic blocky character in the exact center of every single scene (or repeating side-scrolling street walks). Follow these cinematic principles:

1. **Characters are optional — environments & objects tell the story**:
   - Aim for **40%–80% character-free scenes** (or 100% for scenic/instrumental/abstract themes).
   - Use **macro still-life mechanics** (music-box cylinder & gears, vinyl needle, antique hourglass, rain on piano keys, blooming flower petals, snapping iron chains) and **pure landscapes** (storm oceans, alpine blizzards, willow lakes, starry cloud seas) to carry emotion far more powerfully than a tiny repeated sprite.
   - When a character *does* appear at key narrative peaks, elevate the framing: **backlit window silhouette**, **widescreen anime-style pixel eye cut-in**, **distant scale silhouette against massive ocean/sky**, or **expressive close-up** — avoid repeating the same tiny standing doll shot after shot.
2. **Rotate camera perspectives & framing across every cut**:
   - *Macro still-life* (gears, piano keys, sprouting bud, shattering chain links)
   - *Grand wide establishing* (castle skyline, alpine blizzard, willow lake, dawn valley)
   - *Extreme low-angle / high-angle* (looking straight up through gnarled branches at circling crows; top-down abyssal whirlpool)
   - *Widescreen dramatic cut-in* (letterboxed eye close-up, diagonal blade tearing fog)
   - *Interior atmospheric vignette* (rainy French window + piano hall, cozy café, train cabin)
   - *Abstract / symbolic* (stained-glass rose window, wall of judging eyes, beat spectrum pillars)
3. **Scene diversity quota**:
   - Short tracks (`< 90s`): at least **5 distinct locations/perspectives**.
   - Full tracks (`>= 90s`): at least **10–18 distinct locations/perspectives**.
   - Never place two consecutive sections in the same location/framing unless a dramatic full-screen visual transformation occurs (e.g., a frost wave eroding a sunlit meadow pixel-by-pixel).

---

## 3. High-Density 16-Bit Pixel Craftsmanship Checklist

- **3-layer visual depth on every frame**: Combine a rich dithered sky/backdrop (`pe.dither_vgrad` + `pe.draw_starfield_px` / `pe.draw_rich_cloud_px`), textured mid-ground architecture or nature (`pe.draw_mountain_range_px`, `pe.draw_ocean_waves_px`, brick/wood/water-reflection textures), and foreground framing/particles (gnarled branches, rain streaks, snow, floating embers, bokeh).
- **Avoid sparse geometric minimalism** unless the user explicitly chose an Abstract/Minimalist theme — avoid empty solid-color backgrounds with just a couple of thin lines or flat rectangles.
- **Strict integer scaling**: Draw all art on logical canvas (`pe.PW × pe.PH`) and upscale exclusively with `pe.upscale_pixel_canvas()` (`INTER_NEAREST`).
- **Hard pixel art + soft atmosphere**: Keep pixel shapes crisp; add cinematic depth with subtle full-res radial bloom (`add_radial_glow`), sunbeams (`add_sunbeams`), bokeh (`add_bokeh_particles`), and vignette (`add_vignette`).
- **Beat & frequency coupling**: Drive light pulses, lightning, wave crests, blossom pulse, gears, and spectrum bars from `feat["beat_pulse"]`, `feat["kick"]`, `feat["low"]`, `feat["mid"]`, and `feat["high"]`.
- **Clean subtitle safety zone**: Reserve the bottom ~64px (~16 logical px) free of critical focal points so the centered pixel subtitle box never covers faces, flowers, or key props.
