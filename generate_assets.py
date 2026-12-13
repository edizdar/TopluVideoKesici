"""
Asset generator for Toplu Video Kesici.
Produces assets/logo.svg, assets/logo.png, assets/logo_small.png, and assets/icon.ico.
"""
import os
from PIL import Image, ImageDraw

SVG_CONTENT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1a252f"/>
      <stop offset="100%" stop-color="#0f172a"/>
    </linearGradient>
    <linearGradient id="accentGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#10b981"/>
      <stop offset="100%" stop-color="#06b6d4"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="52" fill="url(#bgGrad)" stroke="#334155" stroke-width="4"/>
  <!-- Filmstrip frame -->
  <rect x="38" y="56" width="144" height="144" rx="18" fill="#1e293b" stroke="#38bdf8" stroke-width="5"/>
  <!-- Sprocket holes left -->
  <rect x="48" y="72" width="12" height="16" rx="3" fill="#38bdf8"/>
  <rect x="48" y="102" width="12" height="16" rx="3" fill="#38bdf8"/>
  <rect x="48" y="132" width="12" height="16" rx="3" fill="#38bdf8"/>
  <rect x="48" y="162" width="12" height="16" rx="3" fill="#38bdf8"/>
  <!-- Play triangle -->
  <polygon points="88,92 88,164 148,128" fill="url(#accentGrad)"/>
  <!-- Cut line -->
  <line x1="164" y1="36" x2="164" y2="220" stroke="#f59e0b" stroke-width="6" stroke-dasharray="10 8" stroke-linecap="round"/>
  <!-- Precision blade / scissors badge -->
  <circle cx="196" cy="184" r="36" fill="#10b981" stroke="#0f172a" stroke-width="5"/>
  <path d="M180 174 L212 194 M180 194 L212 174" stroke="#ffffff" stroke-width="6" stroke-linecap="round"/>
  <circle cx="178" cy="172" r="5" fill="none" stroke="#ffffff" stroke-width="3.5"/>
  <circle cx="178" cy="196" r="5" fill="none" stroke="#ffffff" stroke-width="3.5"/>
</svg>
"""


def generate_all(assets_dir: str = None):
    if assets_dir is None:
        assets_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
    os.makedirs(assets_dir, exist_ok=True)

    # 1. Save SVG
    svg_path = os.path.join(assets_dir, "logo.svg")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(SVG_CONTENT)

    # 2. Render 512x512 master RGBA image and downsample for crisp anti-aliasing
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Background rounded rectangle
    d.rounded_rectangle([16, 16, 496, 496], radius=104, fill=(26, 37, 47, 255), outline=(51, 65, 85, 255), width=8)

    # Filmstrip frame
    d.rounded_rectangle([76, 112, 364, 400], radius=36, fill=(30, 41, 59, 255), outline=(56, 189, 248, 255), width=10)

    # Sprocket holes
    for y in (144, 204, 264, 324):
        d.rounded_rectangle([96, y, 120, y + 32], radius=6, fill=(56, 189, 248, 255))

    # Play triangle
    d.polygon([(176, 184), (176, 328), (296, 256)], fill=(16, 185, 129, 255))

    # Dashed amber cut line
    for y in range(72, 430, 36):
        d.line([(328, y), (328, min(y + 20, 440))], fill=(245, 158, 11, 255), width=12)

    # Emerald cut badge
    cx, cy, r = 392, 368, 72
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(16, 185, 129, 255), outline=(15, 23, 42, 255), width=10)

    # Scissors blades inside badge
    d.line([(360, 348), (424, 388)], fill=(255, 255, 255, 255), width=12)
    d.line([(360, 388), (424, 348)], fill=(255, 255, 255, 255), width=12)
    d.ellipse([346, 334, 368, 356], outline=(255, 255, 255, 255), width=7)
    d.ellipse([346, 380, 368, 402], outline=(255, 255, 255, 255), width=7)

    # Save PNGs
    logo_256 = img.resize((256, 256), Image.Resampling.LANCZOS)
    logo_256.save(os.path.join(assets_dir, "logo.png"), format="PNG")

    logo_40 = img.resize((40, 40), Image.Resampling.LANCZOS)
    logo_40.save(os.path.join(assets_dir, "logo_small.png"), format="PNG")

    # Save multi-size ICO
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(os.path.join(assets_dir, "icon.ico"), format="ICO", sizes=ico_sizes)
    print(f"Assets generated in {assets_dir}")


if __name__ == "__main__":
    generate_all()
