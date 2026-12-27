"""Check local opinion output in a fresh Chrome profile. No automated approval."""
import argparse
import html
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

# -I omits the script's own directory. Only import this package's sibling.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_opinion import KINDS, check_public, fingerprint  # noqa: E402

CHECK = r"""
document.fonts.ready.then(() => {
  const q = sel => document.querySelector(sel);
  const all = sel => [...document.querySelectorAll(sel)];
  const doc = q('main');
  const visible = node => node && node.getClientRects().length > 0 &&
      getComputedStyle(node).visibility === 'visible' && +getComputedStyle(node).opacity !== 0;
  const errors = [];
  if (q('#preview')) {
    if (!visible(q('.internal'))) errors.push('review-missing');
    q('label[for="preview"]').click();
    if (all('.internal').some(visible)) errors.push('preview-leak');
    q('#preview').click();
    if (!visible(q('.internal'))) errors.push('review-restore');
  }
  function measure(print) {
    const errors = [], sizes = {Body:[], Aux:[], Svg:[]};
    const width = doc.getBoundingClientRect().width;
    if (doc.scrollWidth > doc.clientWidth+1 || (print && Math.abs(width-178*96/25.4)>1))
      errors.push('page-width');
    if (print && visible(q('.internal'))) errors.push('review-print-leak');
    if (print) for (const block of all('main tr, main figure, main svg')) {
      if (block.getBoundingClientRect().height > 265*96/25.4+1) errors.push('oversize:'+block.tagName);
    }
    for (const e of all('main, main *')) {
      if (e.closest('svg') || ![...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())) continue;
      const type = e.closest('header, .note, small') ? 'Aux' : 'Body';
      const pt = parseFloat(getComputedStyle(e).fontSize)*.75;
      sizes[type].push(pt);
      if (pt < (type==='Aux'?12:14)-.01) errors.push('font-size:'+e.tagName);
      if (!visible(e) || e.scrollWidth > e.clientWidth+1 || e.scrollHeight > e.clientHeight+1)
        errors.push('hidden-or-overflow:'+e.tagName);
    }
    all('svg').forEach((svg,i) => {
      const bounds = svg.getBoundingClientRect();
      if (!svg.querySelector('text') || !visible(svg) || svg.viewBox.baseVal.width !== 840)
        errors.push('svg-frame:'+i);
      const seen = [];
      for (const t of svg.querySelectorAll('text')) {
        const r = t.parentElement.querySelector('rect')?.getBoundingClientRect();
        const b = t.getBoundingClientRect();
        const m = t.getScreenCTM();
        const pt = parseFloat(getComputedStyle(t).fontSize)*Math.hypot(m.c,m.d)*.75;
        sizes.Svg.push(pt);
        if (pt < 11.99) errors.push('svg-font:'+i);
        if (!visible(t) || !r || b.left < Math.max(bounds.left,r.left)-.1 ||
            b.top < Math.max(bounds.top,r.top)-.1 || b.right > Math.min(bounds.right,r.right)+.1 ||
            b.bottom > Math.min(bounds.bottom,r.bottom)+.1) errors.push('svg-bounds:'+i);
        if (seen.some(o => b.left < o.right && b.right > o.left &&
                           b.top < o.bottom && b.bottom > o.top)) errors.push('svg-overlap:'+i);
        seen.push(b);
      }
    });
    if (!sizes.Body.length) errors.push('no-body');
    return {errors, svgLabels:sizes.Svg.length, ...Object.fromEntries(
      Object.entries(sizes).map(([type,pts]) => ['min'+type+'Pt',pts.length?+Math.min(...pts).toFixed(2):null]))};
  }
  const screen = measure(false);
  // Activate all print blocks in the isolated probe. Inspect the actual PDF separately.
  for (const sheet of document.styleSheets) for (const rule of sheet.cssRules) {
    if (rule instanceof CSSMediaRule) {
      if (/^print\b/.test(rule.media.mediaText)) rule.media.mediaText = rule.media.mediaText.replace(/^print\b/, 'all');
      else if (/^screen\b/.test(rule.media.mediaText)) rule.media.mediaText = 'not all';
    }
  }
  const print = measure(true);
  const result = {errors:[...new Set([...errors,...screen.errors,...print.errors])], screen, print,
                  diagrams:all('svg').length, toggle:!!q('#preview')};
  document.body.dataset.inspection = JSON.stringify(result);
});
"""


def browser_path():
    paths = [shutil.which(cmd) for cmd in ("google-chrome", "chromium", "chromium-browser", "chrome")]
    paths.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.getenv(key):
            paths.append(Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe")
    return next((str(p) for p in paths if p and Path(p).is_file()), None)


class StaticPage(HTMLParser):
    """Accept only the inert subset emitted by the two bundled generators."""
    tags = set(("html head title meta style body main header h1 h2 h3 h4 p div section aside "
                "span small b strong em i u br code ol ul li label input table thead tbody "
                "tr th td figure figcaption svg g text rect path circle line").split())
    attrs = set(("lang charset name content http-equiv class type id for colspan rowspan "
                 "xmlns viewbox role aria-label x y x1 x2 y1 y2 width height rx ry fill d "
                 "stroke stroke-width stroke-linejoin cx cy r text-anchor transform").split())

    def __init__(self, name):
        super().__init__()
        self.name = name
        self.review = name == "review.html"
        self.parts = []
        self.csp = False

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        allowed = self.attrs | ({"data-internal"} if self.review else set())
        if (tag not in self.tags or len(data) != len(attrs) or set(data) - allowed or
                any(v is None or re.search(r"url\s*\(", v, re.I) for v in data.values()) or
                (tag == "input" and data.get("type") != "checkbox") or
                (not self.review and ("internal" in data.get("class", "").split() or
                                      "id" in data or "for" in data or tag == "aside"))):
            raise ValueError(self.name + " 허용하지 않은 요소 또는 속성")
        if tag == "meta" and "http-equiv" in data:
            if (self.csp or data["http-equiv"] != "Content-Security-Policy" or
                    data.get("content") != "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'"):
                raise ValueError(self.name + " 콘텐츠 보안 정책 오류")
            self.csp = True
        if not self.review and tag == "meta" and "name" in data and data["name"] != "viewport":
            raise ValueError(self.name + " 전달본 메타데이터 오류")

    def handle_data(self, data):
        if self.lasttag == "style" and re.search(r"url\s*\(|@import|/\*|\\", data, re.I):
            raise ValueError(self.name + " 템플릿 외부 스타일 참조")
        self.parts.append(data)

    def handle_comment(self, data):
        raise ValueError(self.name + " HTML 주석 발견")


def check_web(raw):
    web = json.loads(raw)
    if (not isinstance(web, dict) or set(web) != {"title", "body", "diagrams"} or
            not isinstance(web["diagrams"], list) or len(web["diagrams"]) > len(KINDS)):
        raise ValueError("client.json 필드 오류")
    seen = set()
    texts = [(web["title"], 200), (web["body"], 50000)]
    for item in web["diagrams"]:
        if (not isinstance(item, dict) or set(item) != {"kind", "title", "labels"} or
                item["kind"] not in KINDS or item["kind"] in seen or
                not isinstance(item["labels"], list) or len(item["labels"]) != 3):
            raise ValueError("client.json 도식 형식 오류")
        seen.add(item["kind"])
        texts.append((item["title"], 100))
        texts.extend((label, 20) for label in item["labels"])
    for value, limit in texts:
        if (not isinstance(value, str) or not value.strip() or len(value) > limit or
                re.search(r"<!--|</?[a-z][^>]*>", value, re.I) or
                (limit == 20 and re.search(r"[\r\n]", value))):
            raise ValueError("client.json 전달용 일반 텍스트 오류")
        check_public(value, "client.json")


def read_bundle(folder):
    """Only inspect our generated scriptless, offline, self-contained bundle."""
    files = {}
    for name in ("client.html", "checklist.html", "review.html", "client.json"):
        path = folder / name
        if path.is_symlink():
            raise ValueError("링크된 파일은 검사할 수 없습니다.")
        raw = path.read_text(encoding="utf-8")
        files[name] = raw
        if name != "review.html":
            check_public(raw, name)
        if name == "client.json":
            check_web(raw)
            continue
        parser = StaticPage(name)
        parser.feed(raw)
        parser.close()
        if not parser.csp or raw.count("<main>") != 1 or raw.count("</main>") != 1:
            raise ValueError(name + " 허용하지 않은 HTML")
        if not parser.review:
            check_public("".join(parser.parts), name)
    tag = re.search(r'<meta name="bundle" content="([a-f0-9]{64})">', files["review.html"])
    if not tag:
        raise ValueError("검토본에 산출물 식별자가 없습니다.")
    files["review.html"] = files["review.html"].replace(tag.group(), "", 1)
    if fingerprint(files) != tag.group(1):
        raise ValueError("산출물 내용이나 버전이 달라졌습니다. 원본에서 다시 생성하세요.")
    if files["review.html"].partition("<main>")[2] != files["client.html"].partition("<main>")[2]:
        raise ValueError("검토본과 전달본의 공개 본문이 다릅니다.")
    del files["client.json"]
    return files


def pdf_report(target, strict=False):
    """Inspect physical pages and decoded words where Poppler is installed."""
    info, extract = shutil.which("pdfinfo"), shutil.which("pdftotext")
    if not info or not extract:
        if strict:
            raise ValueError("PDF 정밀 검사에 pdfinfo와 pdftotext가 필요합니다.")
        return {"status": "unverified", "reason": "pdfinfo 또는 pdftotext 없음"}
    meta = subprocess.check_output([info, str(target)], timeout=30).decode("utf-8", errors="replace")
    check_public(meta, target.name)
    if not re.search(r"^JavaScript:\s*no\s*$", meta, re.M) or not re.search(r"^Form:\s*none\s*$", meta, re.M):
        raise ValueError(target.name + " PDF 스크립트·양식 확인 필요")
    xml = subprocess.check_output([extract, "-bbox-layout", "-enc", "UTF-8", str(target), "-"], timeout=45)
    pages = ET.fromstring(xml).findall(".//{*}page")
    if not pages:
        raise ValueError(target.name + " PDF 페이지 없음")
    for i, page in enumerate(pages, 1):
        width, height = float(page.attrib["width"]), float(page.attrib["height"])
        if abs(width-595.28) > 1 or abs(height-841.89) > 1:
            raise ValueError(f"{target.name} {i}쪽 A4 규격 오류")
        words = page.findall(".//{*}word")
        if not words:
            raise ValueError(f"{target.name} {i}쪽 텍스트 없음")
        check_public(" ".join(w.text or "" for w in words), target.name)
        for word in words:
            x1, y1, x2, y2 = (float(word.attrib[k]) for k in ("xMin", "yMin", "xMax", "yMax"))
            if min(x1, y1, width-x2, height-y2) < 1:
                raise ValueError(f"{target.name} {i}쪽 인쇄 영역 이탈")
    return {"status": "passed", "pages": len(pages), "format": "A4"}


def inspect(browser, folder, pdf=False, capture=False, strict_pdf=False):
    files = read_bundle(folder)
    reports = {}
    with tempfile.TemporaryDirectory(prefix="advisory-check-") as tmp:
        work = Path(tmp)

        def chrome(file, *args):
            result = subprocess.run([browser, "--headless", "--no-first-run", "--disable-extensions",
                                     "--disable-background-networking", "--disable-sync", "--no-default-browser-check",
                                     "--host-resolver-rules=MAP * ~NOTFOUND", f"--user-data-dir={work / 'profile'}",
                                     *args, file.as_uri()], capture_output=True, timeout=45, check=True)
            return result.stdout.decode("utf-8")

        for name, raw in files.items():
            # Only the throwaway DOM probe can run JS. Source and PDF files keep the default-deny policy.
            token = secrets.token_hex(16)
            probe = raw.replace("default-src 'none'", f"default-src 'none'; script-src 'nonce-{token}'", 1)
            probe = probe.replace("</body>", f'<script nonce="{token}">{CHECK}</script></body>')
            test = work / ("test-" + name)
            test.write_text(probe, encoding="utf-8")
            dump = chrome(test, "--dump-dom", "--virtual-time-budget=4000", "--window-size=980,1200")
            found = re.search(r'<body data-inspection="([^"]+)"', dump)
            if not found:
                raise ValueError(name + " 브라우저 검사를 실행하지 못했습니다.")
            report = json.loads(html.unescape(found.group(1)))
            if report["toggle"] != (name == "review.html"):
                report["errors"].append("toggle")
            reports[name] = report
            (work / name).write_text(raw, encoding="utf-8")
        if any(item["errors"] for item in reports.values()):
            return {"status": "failed", "files": reports}

        outputs = []
        for name in ("client.html", "checklist.html"):
            source = work / name
            if pdf or strict_pdf:
                target = source.with_suffix(".pdf")
                chrome(source, "--no-pdf-header-footer", f"--print-to-pdf={target}")
                payload = target.read_bytes()
                if not payload.startswith(b"%PDF-") or b"%%EOF" not in payload[-128:] or any(
                        marker in payload for marker in (b"INTERNAL_REVIEW_ONLY", b"file://", b"/EmbeddedFiles")):
                    raise ValueError(name + " PDF 출력 검증 실패")
                reports[name]["pdf"] = pdf_report(target, strict_pdf)
                outputs.append(target)
            if capture:
                image = source.with_suffix(".png")
                chrome(source, "--window-size=900,1250", f"--screenshot={image}")
                if not image.is_file():
                    raise ValueError(name + " 화면 캡처 실패")
                outputs.append(image)
        if any((folder / p.name).exists() for p in outputs):
            raise ValueError("기존 산출물이 있습니다. 새 버전 폴더를 사용하세요.")
        for path in outputs:
            with (folder / path.name).open("xb") as out:
                out.write(path.read_bytes())
        return {"status": "passed", "files": reports, "outputs": [p.name for p in outputs]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--chrome", help="Chrome 또는 Chromium 실행 파일")
    parser.add_argument("--pdf", action="store_true")
    parser.add_argument("--strict-pdf", action="store_true",
                        help="PDF를 생성하고 pdfinfo·pdftotext로 모든 페이지를 검사합니다.")
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    browser = args.chrome or browser_path()
    if not browser or not Path(browser).is_file():
        print(json.dumps({"status": "unverified", "error": "Chrome 실행 파일 없음"}, ensure_ascii=False))
        return 2
    try:
        result = inspect(browser, args.folder, args.pdf, args.capture, args.strict_pdf)
    except (ValueError, OSError, subprocess.SubprocessError, ET.ParseError) as exc:
        result = {"status": "failed", "error": str(exc)}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
