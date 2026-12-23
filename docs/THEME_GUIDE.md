# Astral Neko Prism — Custom Theme Plugin for Google Antigravity

A dual-mode (Dark & Light) native custom theme plugin designed from your two Antigravity character illustrations (`photo-1` Starlight Idol & `photo-2` Cyber Neko Mascot + 4 chibi cats + holographic `>_` terminal cards).

## Included Presets (Paired Dark + Light)

| Preset (`Settings > Appearance > Preset`) | Dark (`mode: "dark"`) | Light (`mode: "light"`) | Visual Focus |
|---|---|---|---|
| **Astral Neko** | `astral-neko-night` | `astral-neko-day` | Flagship dual-character cosmic showcase combining both illustrations + chibi cats |
| **Cyber Neko** | `cyber-neko-night` | `cyber-neko-day` | Spotlights Cyber Neko (`photo-2`) with floating chibi cats & `>_` terminal cards |
| **Starlight Idol** | `starlight-idol-night` | `starlight-idol-day` | Spotlights Celestial Starlight (`photo-1`) with animated prism constellations |

## Install in Antigravity App (`v2.42.0+`)

1. Unzip `astral-neko-prism.zip` into your global Antigravity plugins directory:
   - **Windows (PowerShell):**
     ```powershell
     Expand-Archive -Path .\astral-neko-prism.zip -DestinationPath "$env:USERPROFILE\.gemini\config\plugins\astral-neko-prism" -Force
     ```
   - **macOS / Linux:**
     ```bash
     mkdir -p ~/.gemini/config/plugins/astral-neko-prism && unzip -o astral-neko-prism.zip -d ~/.gemini/config/plugins/astral-neko-prism
     ```
   *(Or run `agy plugin install ./astral-neko-prism` if using the local Antigravity CLI).*
2. Open **Antigravity App → Plugins → Installed**, ensure **Astral Neko Prism** is enabled, and click **Apply** under **Themes** (or choose the preset in **Settings → Appearance → Preset**).

## Install in Antigravity CLI (`v1.6.1+`)

Copy `cli-themes/*.json` into `~/.gemini/antigravity-cli/themes/` (or `%USERPROFILE%\.gemini\antigravity-cli\themes\` on Windows) and switch with `/theme`.

## Design & Accessibility

- **WCAG AA Verified**: Every theme enforces `>= 5.4:1` contrast across body foreground, cards, sidebar, buttons, links, diffs, and all 18 Prism syntax tokens.
- **Quiet 56% Reading Well**: Chat wallpapers keep the center reading column clean and unobstructed while showcasing characters and animated prism elements in the peripheral wings.
- **Script-Free & Reduced-Motion Ready**: Pure SVG + CSS animations with `@media (prefers-reduced-motion: reduce)` support and zero `<script>` or external URLs.
