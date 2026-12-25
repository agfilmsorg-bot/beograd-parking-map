"""Build site/privacy.html and site/support.html: the app's texts (parking-ios-app/store/site, written for
App Store) plus the part about this site (src/pages/privacy-site.*.html). Run by hand when either changes;
the weekly refresh never touches these files."""
import pathlib, re, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/mnt/project-files/parking-ios-app/store/site")
for name in ("privacy.html", "support.html"):
    s = (APP / name).read_text(encoding="utf-8")
    left = re.findall(r"\[[A-Z ]{3,}\]", s)
    if left: sys.exit(f"{name} still has placeholders: {left}")
    if name == "privacy.html":
        sr = (ROOT / "src/pages/privacy-site.sr.html").read_text(encoding="utf-8")
        en = (ROOT / "src/pages/privacy-site.en.html").read_text(encoding="utf-8")
        assert s.count("<h2>English</h2>") == 1 and s.count("</main>") == 1
        s = s.replace("<h2>English</h2>", sr + "<h2>English</h2>").replace("</main>", en + "</main>")
    (ROOT / "site" / name).write_text(s, encoding="utf-8")
    print("wrote site/" + name)
