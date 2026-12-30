#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مدقق وصولية عربي RTL — فحص ثابت محلي (الإصدار الثاني، 2026-12-25).

يفحص ملفات HTML محلية وملفات CSS المحلية المرتبطة بها فقط؛ لا يجلب أي
موقع خارجي ولا يشغّل JavaScript. المكتبة القياسية فقط — لا حزم خارجية.

معيار الحكم: قيمة المستخدم لا العائد المادي — هل يجد صاحب موقع عربي
ما يمنع زائره (قارئ شاشة، لوحة مفاتيح، ضعف بصر) من إتمام خدمته،
بإصلاح عربي واضح، ودون ثقة زائفة أو إنذارات كاذبة تُهدر وقته؟

القواعد:
  R1  تطابق lang المعلنة مع النص الفعلي (مع استثناء fa/ur/ps بالحرف العربي)
  R2  dir=rtl عند غلبة العربية (الاتجاه الفعلي من أقرب سلف معلن:
      dir على <body> يحكم المحتوى ويتقدم على <html>، وdir=auto
      يُحسم بأول حرف قوي الاتجاه؛ وdirection في CSS تُقرأ في
      صورها غير الملتبسة فقط: style مضمّن على html/body وقواعد
      بمحدد html/body/:root خارج @media/@supports — ما عداها حد
      معلن يحتاج نموذج تتابع كاملًا)
  R3  مقاطع لاتينية معرّضة لانعكاس فعلي (ترقيم/أرقام ملاصقة) بلا عزل
  R4  عزل الأرقام والهواتف والبريد والروابط داخل سياق عربي
  R5  CSS فيزيائي (left/right) مقابل منطقي — مضمّن وخارجي محلي
  R6  خط عربي في font-family (بدرجتين: غياب كلي / خط نظام يعرض العربية)
  R7  نماذج: حقول بلا تسمية، واتجاه حقول البريد/الهاتف/الروابط
  R8  أسماء ميسّرة: صور بلا alt، أزرار/روابط بلا اسم أو باسم مبهم،
      aria-label بلغة مخالفة، مراجع aria مكسورة
  R9  بنية: عنوان الصفحة، تسلسل العناوين، معلم main، tabindex موجب،
      جداول بلا رؤوس
  R10 تكبير وتركيز: منع التكبير في viewport، إخفاء إطار التركيز

R7–R10 تُطبق على الصفحات العربية الغالبة أو المعلنة ar فقط؛ الأداة
مكملة لأدوات الوصولية العامة لا بديلة عنها في الصفحات غير العربية.
"""
import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from unicodedata import bidirectional
from urllib.parse import unquote, urlparse

ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
LATIN = re.compile(r"[A-Za-z]")
PHONE = re.compile(r"\+?\d[\d\s\-()]{6,}\d")
EMAIL_URL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|https?://\S+|www\.\S+")
LATIN_RUN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[ .\-/@#][A-Za-z0-9]+)*")
ISOLATE_OPEN = "\u2066\u2067\u2068"  # LRI RLI FSI
ISOLATE_CLOSE = chr(0x2069)  # PDI


def _inside_isolate(text, pos):
    """هل الموضع داخل عزل اتجاه مفتوح (LRI/RLI/FSI بلا PDI مقابل قبله)؟
    العزل بأحرف الاتجاه إصلاح صحيح كـ<bdi>، فيُحترم في كل القواعد."""
    depth = 0
    for c in text[:pos]:
        if c in ISOLATE_OPEN:
            depth += 1
        elif c == ISOLATE_CLOSE:
            depth -= 1
    return depth > 0


def _first_strong_dir(text):
    """اتجاه أول حرف قوي الاتجاه في النص، أو None إن لم يوجد.
    صنف الاتجاه الثنائي L (لاتيني ويوناني وسيريلي…) يحسم ltr،
    وR/AL (عبري وعربي) يحسم rtl؛ الأرقام والترقيم والتشكيل
    ضعيفة أو محايدة فتُتخطى — هكذا يحسم المتصفح dir=auto."""
    for c in text:
        cls = bidirectional(c)
        if cls == "L":
            return "ltr"
        if cls in ("R", "AL"):
            return "rtl"
    return None


ARABIC_FONTS = [
    "noto naskh arabic", "noto kufi arabic", "noto sans arabic",
    "cairo", "tajawal", "amiri", "ibm plex sans arabic", "almarai",
    "rubik", "scheherazade", "lateef", "harmattan", "mada", "changa",
    "el messiri", "markazi", "aref ruqaa", "reem kufi", "readex pro",
    "vazirmatn", "noto nastaliq urdu", "uthmanic", "kfgqpc", "quranic",
]
# خطوط نظام تعرض العربية فعلًا؛ غياب خط عربي مخصص معها مسألة اتساق لا عرض
SYSTEM_ARABIC_FONTS = ["tahoma", "arial", "segoe ui", "traditional arabic",
                       "simplified arabic", "microsoft sans serif", "geeza pro"]
PHYSICAL_CSS = [
    (r"\bmargin-left\s*:", "margin-inline-start"),
    (r"\bmargin-right\s*:", "margin-inline-end"),
    (r"\bpadding-left\s*:", "padding-inline-start"),
    (r"\bpadding-right\s*:", "padding-inline-end"),
    (r"\bborder-left\b", "border-inline-start"),
    (r"\bborder-right\b", "border-inline-end"),
    (r"(?<![-\w])left\s*:", "inset-inline-start"),
    (r"(?<![-\w])right\s*:", "inset-inline-end"),
    (r"\btext-align\s*:\s*left\b", "text-align: start"),
    (r"\btext-align\s*:\s*right\b", "text-align: end"),
    (r"\bfloat\s*:\s*(?:left|right)\b", "float: inline-start/inline-end"),
]
VOID = {"meta", "link", "br", "hr", "img", "input", "source", "wbr", "col"}
VAGUE_LINKS = {"اضغط هنا", "انقر هنا", "هنا", "المزيد", "اقرأ المزيد",
               "اعرف المزيد", "التفاصيل", "رابط", "click here", "here",
               "more", "read more"}
RTL_SCRIPT_LANGS = ("fa", "ur", "ps", "sd", "ckb")
MAX_CSS_FILES, MAX_CSS_BYTES = 20, 1_000_000


def _media_unconditional(media):
    """هل تنطبق الورقة على الشاشة دون شرط؟ print وحدها لا،
    واستعلام بخصائص (max-width…) مشروط فلا يحسم اتجاهًا."""
    if not media:
        return True
    for query in media.lower().split(","):
        q = query.strip()
        if "(" in q:
            continue
        words = [w for w in q.split() if w not in ("only", "and")]
        if not words or words[0] in ("all", "screen"):
            return True
    return False


class Doc(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.html_attrs = {}
        self.body_attrs = None   # سمات أول <body> (وما دُمج من لاحقاته)
        self.stack = []          # dicts: tag, attrs, text[]
        self.texts = []          # (text, isolated_bool)
        # [css, origin, unconditional] بترتيب المستند: رابط خارجي
        # يحجز موضعه عند ظهوره ويُملأ لاحقًا، فالتتابع يرى الترتيب
        # الحقيقي لا «الخارجي دائمًا أخيرًا». unconditional=False
        # لورقة print/مشروطة: تُفحص R5/R6 ولا تحسم اتجاه الصفحة.
        self.css_chunks = []
        self.stylesheets = []    # (href, chunk) of <link rel=stylesheet>
        self._in_style = False
        self._style_unconditional = True
        self.title = ""
        self.headings = []       # levels in order
        self.has_main = False
        self.viewport = ""
        self.ids = set()
        self.label_fors = set()
        self.controls = []       # dicts: tag, attrs, wrapped_label
        self.images = []         # attrs
        self.clickables = []     # dicts: tag, attrs, text, img_alt
        self.positive_tabindex = 0
        self.tables = []         # (rows, th_count)
        self._table_stack = []
        self.aria_refs = []      # (attr, missing-candidate ids, tag)

    def _record_common(self, tag, a):
        if a.get("id"):
            self.ids.add(a["id"])
        # tabindex صالح عند المتصفح أرقام ASCII بإشارة اختيارية فقط؛ قيمة
        # مشوهة (² تمرّ isdigit وتفشل int، أو ٢) يتجاهلها فنتجاهلها:
        # لا انهيار ولا تخمين ولا إنذار على قيمة لا أثر لها فعليًا.
        ti = (a.get("tabindex") or "").strip()
        if re.fullmatch(r"[+-]?[0-9]+", ti) and int(ti) > 0:
            self.positive_tabindex += 1
        for attr in ("aria-labelledby", "aria-describedby"):
            if a.get(attr):
                self.aria_refs.append((attr, a[attr].split(), tag))
        if tag == "main" or a.get("role") == "main":
            self.has_main = True

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self._record_common(tag, a)
        if tag == "html":
            self.html_attrs = a
        if tag == "body":
            if self.body_attrs is None:
                self.body_attrs = a
            else:
                # وسم <body> ثانٍ يدمج المتصفح سماته الناقصة في الأول
                for k, v in a.items():
                    self.body_attrs.setdefault(k, v)
        if "style" in a and a["style"]:
            self.css_chunks.append([a["style"], f"style على <{tag}>", True])
        if tag == "style":
            self._in_style = True
            self._style_unconditional = _media_unconditional(a.get("media"))
        rel = (a.get("rel") or "").lower().split()
        if tag == "link" and "stylesheet" in rel and a.get("href") \
                and "alternate" not in rel and "disabled" not in a:
            chunk = [None, a["href"],
                     _media_unconditional(a.get("media"))]
            self.css_chunks.append(chunk)
            self.stylesheets.append((a["href"], chunk))
        if tag == "meta" and (a.get("name") or "").lower() == "viewport":
            self.viewport = a.get("content") or ""
        if tag == "label" and a.get("for"):
            self.label_fors.add(a["for"])
        if tag == "img":
            self.images.append(a)
            for el in self.stack:
                if el["tag"] in ("a", "button") and a.get("alt"):
                    el["img_alt"] = a["alt"]
        if tag in ("input", "select", "textarea"):
            self.controls.append({
                "tag": tag, "attrs": a,
                "wrapped_label": any(el["tag"] == "label" for el in self.stack)})
        if tag == "table":
            self._table_stack.append([0, 0])
        if self._table_stack:
            if tag == "tr":
                self._table_stack[-1][0] += 1
            elif tag == "th":
                self._table_stack[-1][1] += 1
        if tag not in VOID:
            self.stack.append({"tag": tag, "attrs": a, "text": [], "img_alt": ""})

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False
        if tag == "table" and self._table_stack:
            rows, ths = self._table_stack.pop()
            self.tables.append((rows, ths))
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                el = self.stack[i]
                del self.stack[i:]
                text = "".join(el["text"]).strip()
                if tag == "title":
                    self.title = text
                elif re.fullmatch(r"h[1-6]", tag):
                    self.headings.append(int(tag[1]))
                elif tag in ("a", "button"):
                    self.clickables.append({"tag": tag, "attrs": el["attrs"],
                                            "text": text, "img_alt": el["img_alt"]})
                break

    def handle_data(self, data):
        if self._in_style:
            self.css_chunks.append(
                [data, "<style>", self._style_unconditional])
            return
        if any(el["tag"] in ("script", "style") for el in self.stack):
            return
        for el in self.stack:
            el["text"].append(data)
        if any(el["tag"] == "title" for el in self.stack):
            return
        # dir على <html>/<body> اتجاه صفحة لا عزل مقطع، فلا يكتم R3/R4
        # ولا يحسم وحده؛ العزل ما كان على عنصر داخل المحتوى أو <bdi>.
        isolated = any(el["tag"] == "bdi" or
                       ("dir" in el["attrs"]
                        and el["tag"] not in ("html", "body"))
                       for el in self.stack)
        self.texts.append((data, isolated))


def finding(rule, severity, title, detail, fix):
    return {"rule": rule, "severity": severity, "title": title,
            "detail": detail, "fix": fix}


def _load_local_css(doc, base_dir):
    """يقرأ CSS المحلي المرتبط (و@import المحلي بعمق محدود). لا شبكة أبدًا.
    يعيد (قائمة المفحوص، قائمة غير المفحوص مع السبب) — الصراحة بدل الثقة الزائفة.
    المحتوى يُملأ في موضع الرابط في المستند، والمستورَد بـ@import
    يُدرج قبل مستورِده كما يفعل المتصفح."""
    scanned, unscanned = [], []
    queue = [(href, chunk, 0) for href, chunk in doc.stylesheets]
    seen = set()
    while queue and len(scanned) < MAX_CSS_FILES:
        href, chunk, depth = queue.pop(0)
        href = href.strip()
        parsed = urlparse(href)
        if parsed.scheme in ("http", "https") or href.startswith("//"):
            unscanned.append(f"{href} (خارجي — لا جلب شبكي)")
            continue
        if parsed.scheme or base_dir is None:
            unscanned.append(f"{href} (لا مجلد أساس للبحث المحلي)")
            continue
        rel = unquote(parsed.path)
        path = (Path(base_dir) / rel).resolve()
        if path in seen:
            continue
        seen.add(path)
        if path.suffix.lower() != ".css" or not path.is_file():
            unscanned.append(f"{href} (غير موجود محليًا)")
            continue
        if path.stat().st_size > MAX_CSS_BYTES:
            unscanned.append(f"{href} (أكبر من حد الفحص)")
            continue
        css = path.read_text(encoding="utf-8", errors="replace")
        scanned.append(href)
        chunk[0] = css
        if depth < 2:
            # @import بوسائط media مشروطة لا يحسم اتجاهًا؛ البسيط فقط
            for imp in re.findall(
                    r"@import\s+(?:url\()?['\"]([^'\")]+)['\"]\s*;",
                    css):
                sub = [None, imp, chunk[2]]
                doc.css_chunks.insert(doc.css_chunks.index(chunk), sub)
                queue.append((str(Path(rel).parent / imp), sub,
                              depth + 1))
    # مواضع لم تُملأ (خارجي/مفقود) تُحذف من القائمة لا تُحسب CSS
    doc.css_chunks = [c for c in doc.css_chunks if c[0] is not None]
    return scanned, unscanned


def _css_rules(css_chunks):
    """(selector, declarations, origin) — تقسيم حدسي يكفي لاستثناء [dir=]."""
    rules = []
    for css, origin, _uncond in css_chunks:
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            rules.append((m.group(1).strip(), m.group(2), origin))
    return rules


def _direction_decl(decls):
    """إعلان direction الفائز في كتلة واحدة: (قيمة, !important) أو None.
    داخل الكتلة يفوز !important على العادي مهما كان الترتيب، وبين
    المتساويين يفوز الأخير — كما في المتصفح. التعليقات و«! important»
    بمسافة صالحة. initial تعني ltr وinherit/unset تعنيان «ورّث»؛
    revert وvar() تُتركان (تحتاجان تتابعًا كاملًا) فلا تُخمَّنان."""
    decls = re.sub(r"/\*.*?\*/", "", decls, flags=re.S)
    best = None                # (important, موضع, قيمة)
    for pos, decl in enumerate(decls.split(";")):
        if ":" not in decl:
            continue
        prop, _, value = decl.partition(":")
        if prop.strip().lower() != "direction":
            continue
        value = value.strip().lower()
        m = re.fullmatch(r"(rtl|ltr|initial|inherit|unset)"
                         r"(\s*!\s*important)?", value)
        if not m:
            continue
        val = {"initial": "ltr", "inherit": "inherit",
               "unset": "inherit"}.get(m.group(1), m.group(1))
        cand = (bool(m.group(2)), pos, val)
        if best is None or cand[:2] > best[:2]:
            best = cand
    return (best[2], best[0]) if best else None


def _strip_conditional_blocks(css):
    """يحذف كتل @media/@supports/@container/@keyframes/@font-face
    المتوازنة الأقواس: direction داخلها مشروط فلا يحسم اتجاه الصفحة
    ولا يُحتسب، وإلا فاتنا R2 حقيقي على الشاشات الأخرى."""
    out, i, n = [], 0, len(css)
    pat = re.compile(r"@(?:media|supports|container|keyframes|"
                     r"font-face|page|property)\b", re.I)
    while i < n:
        m = pat.search(css, i)
        if not m:
            out.append(css[i:])
            break
        brace = css.find("{", m.end())
        semi = css.find(";", m.end())
        if brace == -1 or (semi != -1 and semi < brace):
            out.append(css[i:m.end()])
            i = m.end()
            continue
        out.append(css[i:m.start()])
        depth, j = 0, brace
        while j < n:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        i = j + 1
    return "".join(out)


def _extract_layer_blocks(css):
    """يفصل كتل @layer {…} عن غير الطبقي: يعيد (غير_طبقي, [طبقي…]).
    غير الطبقي يفوز على الطبقي في الإعلانات العادية."""
    layered, out, i, n = [], [], 0, len(css)
    pat = re.compile(r"@layer\b[^{;]*\{", re.I)
    while i < n:
        m = pat.search(css, i)
        if not m:
            out.append(css[i:])
            break
        out.append(css[i:m.start()])
        depth, j = 1, m.end()
        while j < n and depth:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
            j += 1
        layered.append(css[m.end():j - 1])
        i = j
    return "".join(out), layered


# محددات الصفحة المدعومة وخصوصيتها الحقيقية (معرّفات, أصناف, أنواع)
_PAGE_SELECTORS = {
    "html": ("html", (0, 0, 1)),
    ":root": ("html", (0, 1, 0)),
    "html:root": ("html", (0, 1, 1)),
    "body": ("body", (0, 0, 1)),
    "html body": ("body", (0, 0, 2)),
    "html>body": ("body", (0, 0, 2)),
}


def _css_page_direction(doc):
    """direction المعلنة في CSS على html/body بصورها غير الملتبسة.

    مفتاح التتابع: (!important, غير طبقي, style مضمّن, الخصوصية
    الثلاثية, ترتيب المستند). الأوراق المشروطة (print/@media) لا
    تحسم. يعيد {tag: (قيمة, مصدر)}.
    """
    candidates = {"html": [], "body": []}
    order = 0

    def scan(css, origin, layered):
        nonlocal order
        # عبارات @import/@charset ليست قواعد؛ حذفها حتى لا تلتصق
        # بمحدد القاعدة التالية («@import …;body{…}»)
        css = re.sub(r"@(?:import|charset)\b[^;{]*;", "", css, flags=re.I)
        # السلاسل المقتبسة تُفرَّغ حتى لا يكسر content:"}" تحليل القواعد
        css = re.sub(r'"(?:\\.|[^"\\])*"', '""', css)
        css = re.sub(r"'(?:\\.|[^'\\])*'", "''", css)
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            decl = _direction_decl(m.group(2))
            if not decl:
                continue
            value, important = decl
            for selector in m.group(1).split(","):
                sel = re.sub(r"\s+", " ", selector.strip().lower())
                sel = sel.replace(" > ", ">")
                if sel not in _PAGE_SELECTORS:
                    continue
                tag, spec = _PAGE_SELECTORS[sel]
                order += 1
                candidates[tag].append(
                    ((important, not layered, False, spec, order),
                     value, f"css:{tag} ({origin})"))

    for css, origin, unconditional in doc.css_chunks:
        if origin.startswith("style على") or not unconditional:
            continue
        css = _strip_conditional_blocks(
            re.sub(r"/\*.*?\*/", "", css, flags=re.S))
        unlayered, layered_blocks = _extract_layer_blocks(css)
        for block in layered_blocks:
            scan(block, origin, layered=True)
        scan(unlayered, origin, layered=False)
    for tag, attrs in (("html", doc.html_attrs),
                       ("body", doc.body_attrs or {})):
        decl = _direction_decl(attrs.get("style") or "")
        if decl:
            value, important = decl
            order += 1
            candidates[tag].append(
                ((important, True, True, (0, 0, 0), order), value,
                 f"css:{tag} (style مضمّن)"))
    return {tag: (max(c)[1], max(c)[2])
            for tag, c in candidates.items() if c}


def audit(html_text, base_dir=None):
    doc = Doc()
    doc.feed(html_text)
    css_scanned, css_unscanned = _load_local_css(doc, base_dir)
    findings = []
    visible = " ".join(t for t, _ in doc.texts)
    ar = len(ARABIC.findall(visible))
    la = len(LATIN.findall(visible))
    total = ar + la
    ar_ratio = (ar / total) if total else 0.0
    arabic_dominant = total >= 20 and ar_ratio >= 0.5
    lang = (doc.html_attrs.get("lang") or "").strip().lower()

    def declared_dir(attrs):
        v = ((attrs or {}).get("dir") or "").strip().lower()
        return v if v in ("rtl", "ltr", "auto") else ""

    # الاتجاه الحاكم للمحتوى من أقرب سلف معلن: dir صالحة على <body>
    # تتقدم على <html> (المحتوى يعيش في body والمتصفح يورّث منه)،
    # وقيمة غير صالحة على body يتجاهلها المتصفح فيرث من html.
    # dir=auto يحسمه أول حرف قوي في النص المرئي خارج المقاطع المعزولة
    # (dir على عنصر فرعي أو <bdi> لا يحسم اتجاه أصله)، وغياب حرف قوي
    # أو قيمة غائبة/غير صالحة عند الجذر يعني ltr. R2 وR7 يحكمان على
    # الفعلي لا الحرفي، فلا إنذار كاذب ولا فوات.
    body_dir = declared_dir(doc.body_attrs)
    html_dir = declared_dir(doc.html_attrs)
    if body_dir:
        direction, dir_source = body_dir, "body"
    elif html_dir:
        direction, dir_source = html_dir, "html"
    else:
        direction, dir_source = "", None
    # direction في CSS (المؤلف) تتقدم على تعيين dir في ورقة وكيل
    # المستخدم للعنصر نفسه، وdir على body تتقدم على ما يورّث من
    # html. الحسم عنصرًا عنصرًا: CSS العنصر، ثم dir العنصر، ثم الوراثة.
    css_dir = _css_page_direction(doc)

    def resolve_element(tag, declared, parent):
        if tag in css_dir:
            value, source = css_dir[tag]
            if value != "inherit":
                return value, source
            return parent, source
        if declared in ("rtl", "ltr"):
            return declared, tag
        if declared == "auto":
            return (_first_strong_dir(
                " ".join(t for t, isolated in doc.texts
                         if not isolated)) or "ltr"), tag
        return parent, None

    html_effective, _html_src = resolve_element("html", html_dir, "ltr")
    effective_dir, effective_source = resolve_element(
        "body", body_dir, html_effective)
    if effective_source is None:
        effective_source = _html_src
    rtl_script_lang = lang.split("-")[0] in RTL_SCRIPT_LANGS
    target_page = arabic_dominant or lang.startswith("ar")

    # R1 — lang
    if arabic_dominant and not lang:
        findings.append(finding("R1", "حرج", "لا لغة معلنة رغم غلبة العربية",
            f"النص العربي {ar_ratio:.0%} من الحروف ولا يوجد lang على <html>؛ قارئ الشاشة سينطق بغير العربية.",
            'أضف: <html lang="ar" dir="rtl">'))
    elif arabic_dominant and not lang.startswith("ar") and not rtl_script_lang:
        findings.append(finding("R1", "حرج", f"lang المعلنة «{lang}» لا تطابق النص العربي",
            f"النص العربي {ar_ratio:.0%} من الحروف لكن lang=\"{lang}\"؛ نطق قارئ الشاشة وفهرسة البحث يخطئان.",
            'غيّرها إلى lang="ar" (أو ar-MA / ar-EG بحسب الجمهور).'))
    elif lang.startswith("ar") and total >= 20 and ar_ratio < 0.2:
        findings.append(finding("R1", "تنبيه", "lang عربية لكن النص ليس عربيًا في معظمه",
            f"العربية {ar_ratio:.0%} فقط من الحروف؛ ربما قالب منسوخ لم تُحدّث لغته.",
            "راجع lang أو حدّد lang لكل مقطع بلغته."))
    elif not lang and total >= 20:
        findings.append(finding("R1", "تنبيه", "لا lang معلنة",
            "غياب lang يخالف WCAG 3.1.1 مهما كانت اللغة.",
            'أضف lang المناسبة إلى <html>.'))

    # R2 — dir (على الاتجاه الفعلي: auto العربي الأول RTL فلا إنذار،
    # وdir على <body> يحكم المحتوى ولو خالف <html>)
    if arabic_dominant and effective_dir != "rtl":
        on_body = dir_source == "body"
        css_ltr = bool(effective_source
                       and effective_source.startswith("css:"))
        if css_ltr:
            title = (f"direction:ltr في CSS ({effective_source}) "
                     "رغم غلبة العربية")
        elif not direction:
            title = "لا dir=rtl رغم غلبة العربية"
        elif direction == "auto":
            title = "dir=\"auto\" لم يُحسم إلى RTL رغم غلبة العربية"
        else:
            title = f"dir=\"{direction}\" رغم غلبة العربية"
        if on_body:
            title += " (على <body>)"
        findings.append(finding("R2", "حرج", title,
            "ترتيب الأعمدة وعلامات الترقيم والأرقام قد تنعكس بصريًا عن ترتيب القراءة."
            + (" dir على <body> هو الحاكم للمحتوى ويتقدم على <html>،"
               " فإصلاح <html> وحده لا يكفي." if on_body else "")
            + (" أول حرف قوي الاتجاه في الصفحة غير عربي (أو لا حرف قوي"
               " أصلًا فيسود افتراضي LTR)، فلم يحسم المتصفح auto إلى RTL؛"
               " dir=auto لا يكفي هنا." if direction == "auto" else "")
            + (" direction في CSS تتقدم على dir في المتصفح، فإصلاح "
               "dir وحده لا يكفي ما بقيت القاعدة." if css_ltr else ""),
            ('غيّر قاعدة direction في CSS إلى rtl أو احذفها وأضف '
             'dir="rtl" إلى <html>.' if css_ltr else
             'غيّر dir على <body> إلى "rtl" (أو احذفه وأضف dir="rtl" إلى '
             '<html>)، وdir="ltr" للمقاطع الأجنبية وحدها.' if on_body else
             'أضف dir="rtl" إلى <html>، وdir="ltr" للمقاطع الأجنبية وحدها.')))

    # R3 — لاتيني معرّض لانعكاس فعلي فقط: خوارزمية الاتجاه الثنائي تعرض
    # اسمًا لاتينيًا مجردًا وسط جملة عربية عرضًا سليمًا، فلا نعلّمه (إنذار
    # كاذب يهدر وقت المستخدم). الخطر عند ترقيم/أرقام ملاصقة أو داخل المقطع.
    risky = []
    for text, isolated in doc.texts:
        if isolated or not ARABIC.search(text):
            continue
        for m in LATIN_RUN.finditer(text):
            seg = m.group(0).strip()
            if len(LATIN.findall(seg)) < 4 or _inside_isolate(text, m.start()):
                continue
            if "@" in seg or "://" in seg:
                continue  # البريد/الرابط تغطيه R4 وحدها — لا ازدواج في العد
            before = text[:m.start()].rstrip()[-1:] 
            after = text[m.end():].lstrip()[:1]
            internal = bool(re.search(r"[\d\-/@#]", seg)) or "." in seg
            # paired brackets mirror correctly under bidi; trailing sentence
            # punctuation is normal — only unpaired brackets are a jump risk
            paired = (before, after) in [("(",")"),("[","]"),("{","}")]
            adjacent = (before in "([{" or after in ")]}") and not paired
            if internal or adjacent:
                risky.append(seg[:60])
    if risky:
        findings.append(finding("R3", "متوسط",
            f"{len(risky)} مقطعًا لاتينيًا بترقيم/أرقام ملاصقة بلا عزل اتجاه",
            "أمثلة: " + " | ".join(f"«{r}»" for r in risky[:3]) +
            " — الترقيم الملاصق قد يقفز إلى الطرف الآخر بصريًا.",
            'اعزل المقطع: <bdi>…</bdi> أو <span dir="ltr" lang="en">…</span>، '
            'وخصوصًا أسماء المستخدمين والمحتوى المجهول الاتجاه.'))

    # R4 — أرقام/هواتف وبريد وروابط غير معزولة داخل سياق عربي
    exposed = []
    for text, isolated in doc.texts:
        if isolated or not ARABIC.search(text):
            continue
        for m in PHONE.finditer(text):
            seg = m.group(0).strip()
            if sum(c.isdigit() for c in seg) >= 7 and \
                    not _inside_isolate(text, m.start()):
                exposed.append(seg)
        exposed += [m.group(0) for m in EMAIL_URL.finditer(text)
                    if not _inside_isolate(text, m.start())]
    if exposed:
        findings.append(finding("R4", "متوسط",
            f"{len(exposed)} رقمًا/هاتفًا/بريدًا/رابطًا داخل نص عربي بلا عزل",
            "أمثلة: " + "، ".join(exposed[:3]) +
            " — علامة + والترقيم قد تُعرض في غير موضعها فينسخ الزائر رقمًا خاطئًا.",
            'اعزلها: <bdi>+212 6 12 34 56 78</bdi>، وللروابط القابلة للنقر '
            'dir="ltr" على الرابط نفسه.'))

    # R5 — CSS فيزيائي (مضمّن وخارجي محلي؛ تُستثنى قواعد [dir=] المقصودة)
    physical, logical_count = [], 0
    for selector, decls, origin in _css_rules(doc.css_chunks):
        low = decls.lower()
        logical_count += len(re.findall(
            r"inline-(?:start|end)|text-align\s*:\s*(?:start|end)", low))
        if "[dir" in selector.lower().replace(" ", ""):
            continue
        for pat, logical in PHYSICAL_CSS:
            physical += [(origin, logical)] * len(re.findall(pat, low))
    for css, origin, _uncond in doc.css_chunks:  # style مضمّن بلا محددات
        if origin.startswith("style على"):
            low = css.lower()
            logical_count += len(re.findall(
                r"inline-(?:start|end)|text-align\s*:\s*(?:start|end)", low))
            for pat, logical in PHYSICAL_CSS:
                physical += [(origin, logical)] * len(re.findall(pat, low))
    if physical:
        sugg = sorted({s for _, s in physical})
        origins = sorted({o for o, _ in physical})
        findings.append(finding("R5", "متوسط" if arabic_dominant else "تنبيه",
            f"{len(physical)} خاصية CSS فيزيائية (left/right) مقابل {logical_count} منطقية",
            "في: " + "، ".join(origins[:4]) +
            ". الفيزيائية لا تنعكس تلقائيًا في RTL فتكسر التخطيط عند تبديل اللغة.",
            "استبدل بالمنطقية: " + "، ".join(sugg[:6]) + "."))

    # R6 — خط عربي (font-family والاختصار font ومتغيرات CSS)
    all_css = " ".join(c for c, _o, _u in doc.css_chunks).lower()
    families = re.findall(r"font-family\s*:\s*([^;}]+)", all_css)
    families += re.findall(r"(?<![-\w])font\s*:\s*([^;}]+)", all_css)
    if arabic_dominant:
        has_arabic_font = any(f in all_css for f in ARABIC_FONTS) and bool(families)
        has_system = any(any(f in fam for f in SYSTEM_ARABIC_FONTS) for fam in families)
        if not families:
            findings.append(finding("R6", "تنبيه", "لا font-family معلنة لنص عربي",
                "سيُعرض النص بخط النظام الافتراضي؛ التشكيل وعلامات الوقف قد تظهر ناقصة أو متفاوتة"
                + (" (وملفات CSS خارجية غير مفحوصة قد تعلنها — انظر التقرير)." if css_unscanned else "."),
                "أضف سلسلة فيها خط عربي: font-family:'Noto Naskh Arabic','Segoe UI',sans-serif"))
        elif not has_arabic_font and has_system:
            findings.append(finding("R6", "تنبيه", "خط نظام يعرض العربية دون خط عربي مخصص",
                "المعلن: " + "؛ ".join(f.strip() for f in families[:3]) +
                " — العربية ستُعرض، لكن التشكيل والهوية يختلفان بين الأجهزة.",
                "أضف خطًا عربيًا قبل خط النظام، مثل 'IBM Plex Sans Arabic' أو 'Noto Naskh Arabic'."))
        elif not has_arabic_font:
            findings.append(finding("R6", "متوسط", "font-family بلا خط عربي معروف",
                "المعلن: " + "؛ ".join(f.strip() for f in families[:3]),
                "أضف خطًا عربيًا قبل الاحتياطي العام، مثل 'Noto Naskh Arabic' أو 'IBM Plex Sans Arabic'."))

    if target_page:
        findings += _forms(doc, effective_dir)
        findings += _names(doc, arabic_dominant)
        findings += _structure(doc, arabic_dominant, total)
        findings += _zoom_focus(doc)

    stats = {"arabic_chars": ar, "latin_chars": la,
             "arabic_ratio": round(ar_ratio, 3), "lang": lang or None,
             "dir": direction or None, "dir_source": dir_source,
             "effective_dir": effective_dir,
             "effective_dir_source": effective_source,
             "css_scanned": css_scanned, "css_unscanned": css_unscanned}
    return {"stats": stats, "findings": findings}


def _labelled(doc, ctl):
    a = ctl["attrs"]
    return bool(ctl["wrapped_label"] or (a.get("id") and a["id"] in doc.label_fors)
                or (a.get("aria-label") or "").strip()
                or (a.get("aria-labelledby") or "").strip())


def _forms(doc, effective_dir):
    out, unlabeled, wrong_dir, no_autocomplete = [], [], [], []
    for ctl in doc.controls:
        a, tag = ctl["attrs"], ctl["tag"]
        typ = (a.get("type") or "text").lower() if tag == "input" else tag
        if typ in ("hidden", "submit", "button", "reset", "image"):
            continue
        name = a.get("name") or a.get("id") or typ
        if not _labelled(doc, ctl):
            hint = " (placeholder وحده ليس تسمية: يختفي عند الكتابة ولا يُنطق دائمًا)" \
                if a.get("placeholder") else ""
            unlabeled.append(f"{tag}[{typ}] «{name}»{hint}")
        if typ in ("email", "tel", "url") and effective_dir == "rtl" \
                and (a.get("dir") or "").lower() not in ("ltr", "auto"):
            wrong_dir.append(f"{typ} «{name}»")
        if typ in ("email", "tel") and not a.get("autocomplete"):
            no_autocomplete.append(typ)
    if unlabeled:
        out.append(finding("R7", "حرج", f"{len(unlabeled)} حقل نموذج بلا تسمية",
            "؛ ".join(unlabeled[:4]) +
            " — مستخدم قارئ الشاشة يسمع «حقل تحرير» فقط فلا يعرف ما يُطلب منه.",
            'اربط كل حقل بتسمية ظاهرة: <label for="phone">رقم الهاتف</label> '
            '<input id="phone" type="tel" dir="ltr" autocomplete="tel">.'))
    if wrong_dir:
        out.append(finding("R7", "متوسط",
            f"{len(wrong_dir)} حقل بريد/هاتف/رابط يرث اتجاه RTL",
            "؛ ".join(wrong_dir[:4]) +
            " — المؤشر وعلامة + و@ يقفزان فيكتب الزائر قيمته معكوسة الترتيب بصريًا.",
            'أضف dir="ltr" لحقول email/tel/url (والتسمية العربية تبقى RTL).'))
    if no_autocomplete:
        out.append(finding("R7", "تنبيه", "حقول بريد/هاتف بلا autocomplete",
            "غيابه يخالف WCAG 1.3.5 ويمنع الملء التلقائي الذي يعتمد عليه كثيرون.",
            'autocomplete="email" للبريد و"tel" للهاتف و"name" للاسم.'))
    return out


def _names(doc, arabic_dominant):
    out = []
    no_alt = [i for i in doc.images if "alt" not in i]
    if no_alt:
        out.append(finding("R8", "متوسط", f"{len(no_alt)} صورة بلا alt",
            "قارئ الشاشة ينطق اسم الملف أو يتجاوز محتوى قد يحمل معلومة (إعلان، خريطة، وثيقة).",
            'alt عربي يصف المعلومة، وalt="" فارغ صراحة للزخرفية فقط.'))
    empty, vague, latin_aria = [], [], []
    for c in doc.clickables:
        a = c["attrs"]
        if c["tag"] == "a" and not a.get("href"):
            continue
        name = (a.get("aria-label") or "").strip() or c["text"] or c["img_alt"] \
            or (a.get("title") or "").strip()
        if not name and not a.get("aria-labelledby"):
            empty.append(c["tag"])
        elif c["text"].strip().lower() in VAGUE_LINKS and not (a.get("aria-label") or "").strip():
            vague.append(c["text"].strip())
        aria = (a.get("aria-label") or "").strip()
        if arabic_dominant and aria and LATIN.search(aria) and not ARABIC.search(aria):
            latin_aria.append(aria[:40])
    if empty:
        out.append(finding("R8", "حرج", f"{len(empty)} زر/رابط بلا اسم ميسّر",
            "غالبًا زر أيقونة فقط؛ قارئ الشاشة ينطق «زر» دون وظيفته فيتوقف إتمام الخدمة.",
            'أضف نصًا ظاهرًا أو aria-label عربيًا: aria-label="إغلاق".'))
    if vague:
        out.append(finding("R8", "متوسط", f"{len(vague)} رابطًا باسم مبهم",
            "أمثلة: " + "، ".join(f"«{v}»" for v in vague[:3]) +
            " — من يتصفح بقائمة الروابط لا يعرف وجهتها.",
            'سمِّ الوجهة: «اقرأ شروط التسجيل» بدل «اقرأ المزيد».'))
    if latin_aria:
        out.append(finding("R8", "تنبيه",
            f"{len(latin_aria)} aria-label بلاتينية فقط على صفحة عربية",
            "أمثلة: " + "، ".join(latin_aria[:3]) +
            " — إن كان نص واجهة غير مترجم (Close/Search) يُنطق بصوت عربي فيتشوه؛ "
            "أما اسم علامة مقصود فتجاهل هذا التنبيه.",
            "ترجم aria-label إلى عربية الصفحة، أو حدّد lang على العنصر إن كان مقصودًا."))
    broken = [(attr, i, tag) for attr, ids, tag in doc.aria_refs
              for i in ids if i not in doc.ids]
    if broken:
        out.append(finding("R8", "متوسط", f"{len(broken)} مرجع aria إلى معرّف غير موجود",
            "أمثلة: " + "، ".join(f"{attr}=\"{i}\" على <{t}>" for attr, i, t in broken[:3]) +
            " — الاسم أو الوصف الموعود لا يصل قارئ الشاشة أصلًا.",
            "صحّح المعرّف أو أضف العنصر المشار إليه."))
    return out


def _structure(doc, arabic_dominant, total_letters):
    out = []
    if not doc.title:
        out.append(finding("R9", "متوسط", "لا عنوان <title> للصفحة",
            "العنوان أول ما ينطقه قارئ الشاشة وما يظهر في التبويب ونتائج البحث.",
            "أضف عنوانًا عربيًا وصفيًا في <head>."))
    elif arabic_dominant and not ARABIC.search(doc.title):
        out.append(finding("R9", "تنبيه", "عنوان الصفحة بلا عربية رغم غلبتها",
            f"العنوان: «{doc.title[:60]}» — ربما قالب لم يُترجم.",
            "ترجم <title> إلى عربية تصف الصفحة."))
    skips = [(a, b) for a, b in zip(doc.headings, doc.headings[1:]) if b > a + 1]
    if skips:
        out.append(finding("R9", "متوسط", "قفز في تسلسل العناوين",
            "، ".join(f"h{a} ثم h{b}" for a, b in skips[:3]) +
            " — من يتنقل بالعناوين يظن قسمًا مفقودًا.",
            "رتّب العناوين بلا قفز: h1 ثم h2 ثم h3 بحسب البنية لا الحجم."))
    if total_letters >= 100 and 1 not in doc.headings:
        out.append(finding("R9", "تنبيه", "لا عنوان رئيسي h1",
            "الصفحة ذات محتوى بلا h1 تصعّب على قارئ الشاشة تحديد موضوعها.",
            "أضف h1 واحدًا يلخص الصفحة."))
    if total_letters >= 100 and not doc.has_main:
        out.append(finding("R9", "تنبيه", "لا معلم <main> للمحتوى الرئيسي",
            "بلا معالم يضطر مستخدم قارئ الشاشة لاجتياز القوائم في كل صفحة.",
            "غلّف المحتوى الرئيسي بـ<main> والقوائم بـ<nav> والتذييل بـ<footer>."))
    if doc.positive_tabindex:
        out.append(finding("R9", "متوسط",
            f"{doc.positive_tabindex} عنصرًا بـtabindex موجب",
            "tabindex أكبر من صفر يكسر ترتيب التنقل بلوحة المفاتيح عن ترتيب القراءة، "
            "وفي RTL يظهر القفز مضاعفًا.",
            "احذفه ودع ترتيب DOM يقود التركيز؛ tabindex=\"0\" أو \"-1\" فقط عند الحاجة."))
    bad_tables = [(r, t) for r, t in doc.tables if r >= 2 and t == 0]
    if bad_tables:
        out.append(finding("R9", "متوسط", f"{len(bad_tables)} جدول بيانات بلا رؤوس <th>",
            "بلا رؤوس لا يربط قارئ الشاشة الخلية بعمودها وصفها.",
            'استخدم <th scope="col"> و<th scope="row">، و<caption> عربيًا للجدول.'))
    return out


def _zoom_focus(doc):
    out = []
    vp = doc.viewport.lower().replace(" ", "")
    # maximum-scale مشوهة (1.2.3 أو نقطة وحيدة) لا تنهار ولا تُخمَّن
    # (لا نقرأ 1.2 من 1.2.3): تُتجاهل وحدها، وبقية viewport تُفحص عاديًا.
    max_scale = re.search(r"maximum-scale=([^,;]+)", vp)
    scale = float(max_scale.group(1)) if max_scale and re.fullmatch(
        r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)(e[+-]?[0-9]+)?",
        max_scale.group(1)) else None
    if "user-scalable=no" in vp or "user-scalable=0" in vp or \
            (scale is not None and scale < 2):
        out.append(finding("R10", "حرج", "viewport يمنع التكبير",
            f"المحتوى: «{doc.viewport}» — ضعيف البصر لا يستطيع تكبير النص العربي "
            "فيترك الصفحة (WCAG 1.4.4).",
            'احذف user-scalable=no وmaximum-scale؛ يكفي width=device-width, initial-scale=1.'))
    all_css = " ".join(c for c, _o, _u in doc.css_chunks).lower()
    if re.search(r"outline\s*:\s*(?:none|0)\b", all_css):
        focus_alt = bool(re.search(
            r":focus[^{]*\{[^}]*(?:outline\s*:\s*(?!none|0)|box-shadow|border)",
            all_css))
        if not focus_alt:
            out.append(finding("R10", "متوسط", "إطار التركيز مخفي دون بديل",
                "outline:none بلا أسلوب :focus بديل يجعل التنقل بلوحة المفاتيح أعمى: "
                "لا يُعرف أين يقف التركيز.",
                "أعد إطارًا واضحًا عند :focus-visible بدل حذفه."))
    return out


SEV_ORDER = {"حرج": 0, "متوسط": 1, "تنبيه": 2}


def report_ar(name, result):
    s, fs = result["stats"], result["findings"]
    counts = {sev: sum(1 for f in fs if f["severity"] == sev) for sev in SEV_ORDER}
    lines = [f"# تقرير تدقيق RTL والوصولية العربية — {name}", "",
             f"- حروف عربية: {s['arabic_chars']} | لاتينية: {s['latin_chars']} | نسبة العربية: {s['arabic_ratio']:.0%}",
             f"- lang المعلنة: {s['lang'] or '—'} | dir: {s['dir'] or '—'}"
             + (" (على <body> — يحكم المحتوى ويتقدم على <html>)"
                if s.get("dir_source") == "body" else "")
             + (f" (فعليًا {s['effective_dir']} بأول حرف قوي)"
                if s["dir"] == "auto" else ""),
             f"- CSS مفحوص محليًا: {len(s['css_scanned'])}"
             + (f" ({'، '.join(s['css_scanned'])})" if s["css_scanned"] else ""),
             ]
    if s["css_unscanned"]:
        lines.append(f"- CSS غير مفحوص (لا حكم عليه): {'؛ '.join(s['css_unscanned'])}")
    lines += [f"- النتائج: {len(fs)} (حرج {counts['حرج']}، متوسط {counts['متوسط']}، تنبيه {counts['تنبيه']})", ""]
    if not fs:
        lines.append("✅ لا ملاحظات على القواعد العشر في هذا الفحص الثابت. (لا يعني مطابقة WCAG كاملة ولا بديل عن قارئ شاشة فعلي.)")
    for f in sorted(fs, key=lambda x: SEV_ORDER[x["severity"]]):
        lines += [f"## [{f['rule']}] {f['title']} — خطورة: {f['severity']}",
                  f["detail"], f"**الإصلاح المقترح:** {f['fix']}", ""]
    lines.append("— فحص ثابت محلي: لا JavaScript، وdirection في CSS بصورها غير الملتبسة على html/body فقط، ولا تباين ألوان محسوب ولا قارئ شاشة فعلي؛ "
                 "ابدأ بالحرج ثم المتوسط، وأعد الفحص بعد الإصلاح.")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description="مدقق وصولية عربي RTL (ملفات محلية فقط)")
    p.add_argument("files", nargs="+", help="ملفات HTML محلية")
    p.add_argument("--json", action="store_true", help="إخراج JSON بدل التقرير العربي")
    p.add_argument("--fail-on-critical", action="store_true",
                   help="رمز خروج 1 عند وجود نتيجة حرجة (لـCI)")
    args = p.parse_args(argv)
    exit_code = 0
    for name in args.files:
        path = Path(name)
        if not path.is_file():
            print(f"غير موجود: {name}", file=sys.stderr)
            exit_code = 2
            continue
        result = audit(path.read_text(encoding="utf-8", errors="replace"),
                       base_dir=path.parent)
        if args.json:
            print(json.dumps({"file": name, **result}, ensure_ascii=False, indent=2))
        else:
            print(report_ar(name, result), "\n")
        if args.fail_on_critical and any(f["severity"] == "حرج" for f in result["findings"]):
            exit_code = max(exit_code, 1)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
