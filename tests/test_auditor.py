#!/usr/bin/env python3
"""اختبارات آلية — unittest من المكتبة القياسية فقط.
تشغيل: python3 -m unittest discover -s tests -v
كل قاعدة R1..R10 تُثبت ناجحة في عينة وفاشلة في أخرى، مع حالات واقعية
البنية (بوابة خدمة ومتجر بملفات CSS خارجية محلية) وحالات إنذار كاذب."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from auditor import audit  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"


def audit_file(path):
    return audit(path.read_text(encoding="utf-8"), base_dir=path.parent)


def rules(name):
    return {f["rule"] for f in audit_file(SAMPLES / name)["findings"]}


AR = "هذا نص عربي طويل بما يكفي لغلبة العربية على الصفحة كلها هنا تماما"


def page(body, attrs='lang="ar" dir="rtl"',
         css="body{font-family:'Noto Naskh Arabic',sans-serif}",
         head_extra="", title="صفحة عربية للاختبار"):
    return (f"<html {attrs}><head><title>{title}</title>{head_extra}"
            f"<style>{css}</style></head><body><main>{body}</main></body></html>")


def found(html, base_dir=None):
    return {f["rule"] for f in audit(html, base_dir=base_dir)["findings"]}


def severities(html, rule):
    return {f["severity"] for f in audit(html)["findings"] if f["rule"] == rule}


class TestSamples(unittest.TestCase):
    def test_good_passes_all(self):
        self.assertEqual(rules("good.html"), set())

    def test_bad_fails_all_ten(self):
        self.assertEqual(rules("bad.html"),
                         {f"R{i}" for i in range(1, 11)})

    def test_partial_only_css_and_font(self):
        self.assertEqual(rules("partial.html"), {"R5", "R6"})

    def test_english_page_not_flagged(self):
        self.assertEqual(rules("english.html"), set())

    def test_realistic_gov_external_css_and_forms(self):
        result = audit_file(SAMPLES / "realistic" / "gov.html")
        got = {f["rule"] for f in result["findings"]}
        self.assertEqual(got, {"R4", "R5", "R7", "R8", "R9", "R10"})
        # CSS المحلي و@import فُحصا، والخارجي الشبكي صُرّح به غير مفحوص
        self.assertEqual(result["stats"]["css_scanned"],
                         ["gov.css", "gov-extra.css"])
        self.assertEqual(len(result["stats"]["css_unscanned"]), 1)
        # WhatsApp المجردة وسط الجملة لا تُعلَّم (إنذار كاذب في الإصدار الأول)
        self.assertNotIn("R3", got)

    def test_realistic_shop_passes(self):
        self.assertEqual(rules("realistic/shop.html"), set())


class TestOriginalRules(unittest.TestCase):
    def test_r1_missing_lang(self):
        self.assertIn("R1", found(page(f"<p>{AR}</p>", attrs='dir="rtl"')))

    def test_r1_wrong_lang(self):
        self.assertIn("R1", found(page(f"<p>{AR}</p>", attrs='lang="fr" dir="rtl"')))

    def test_r1_persian_script_lang_not_flagged(self):
        fa = "این یک متن فارسی طولانی برای آزمایش صفحه وب فارسی است امروز"
        self.assertNotIn("R1", found(page(f"<p>{fa}</p>", attrs='lang="fa" dir="rtl"')))

    def test_r2_missing_dir(self):
        self.assertIn("R2", found(page(f"<p>{AR}</p>", attrs='lang="ar"')))

    def test_r3_parenthesized_latin_not_flagged(self):
        # Real-page evidence 2026-12-25: paired parens mirror correctly
        # under bidi ("(Google AdMob)" on the live privacy page) — flagging
        # it was a false alarm. Unpaired/internal punctuation still flags.
        html = page(f"<p>{AR} عبر منصة (Digital Services Portal) الرسمية</p>")
        self.assertNotIn("R3", found(html))
        html = page(f"<p>{AR} عبر منصة Digital-Portal/2 الرسمية اليوم</p>")
        self.assertIn("R3", found(html))

    def test_r3_plain_brand_not_flagged(self):
        html = page(f"<p>{AR} عبر WhatsApp الرسمية للتواصل اليومي</p>")
        self.assertNotIn("R3", found(html))

    def test_r3_isolated_passes(self):
        html = page(f"<p>{AR} عبر (<bdi>Digital Services Portal</bdi>) الرسمية</p>")
        self.assertNotIn("R3", found(html))

    def test_r4_phone_unisolated(self):
        self.assertIn("R4", found(page(f"<p>{AR} اتصل +212 6 12 34 56 78 الآن</p>")))

    def test_r4_email_unisolated_not_double_counted(self):
        got = found(page(f"<p>{AR} راسلنا على contact@example.ma اليوم</p>"))
        self.assertIn("R4", got)
        self.assertNotIn("R3", got)

    def test_r4_phone_isolated_passes(self):
        html = page(f"<p>{AR} اتصل <bdi>+212 6 12 34 56 78</bdi> الآن</p>")
        self.assertNotIn("R4", found(html))

    def test_r4_short_number_not_flagged(self):
        self.assertNotIn("R4", found(page(f"<p>{AR} في سنة 2026 ميلادية</p>")))

    def test_unicode_isolate_controls_respected(self):
        # عزل بأحرف الاتجاه (LRI/FSI…PDI) إصلاح صحيح كـ<bdi> تمامًا؛
        # كان يُحترم للهاتف فقط ويُعلَّم زورًا للبريد والرابط والمقطع اللاتيني
        lri, fsi, pdi = "⁦", "⁨", "⁩"
        for body in (
            f"<p>{AR} راسلنا {lri}contact@example.ma{pdi} اليوم</p>",
            f"<p>{AR} راسلنا &#x2066;contact@example.ma&#x2069; اليوم</p>",
            f"<p>{AR} زر {fsi}https://example.ma/x{pdi} اليوم</p>",
            f"<p>{AR} عبر {lri}Digital-Portal/2{pdi} الرسمية</p>",
        ):
            got = found(page(body))
            self.assertNotIn("R3", got, body)
            self.assertNotIn("R4", got, body)

    def test_closed_isolate_before_email_still_flagged(self):
        # عزل أُغلق قبل البريد لا يحميه — لا إصلاح مفرط الاتساع
        html = page(f"<p>{AR} ⁦شيء⁩ راسلنا contact@example.ma اليوم</p>")
        self.assertIn("R4", found(html))

    def test_r5_physical_css(self):
        html = page(f"<p>{AR}</p>", css="body{font-family:'Cairo',sans-serif;margin-left:1rem}")
        self.assertIn("R5", found(html))

    def test_r5_logical_css_passes(self):
        html = page(f"<p>{AR}</p>", css="body{font-family:'Cairo',sans-serif;margin-inline-start:1rem}")
        self.assertNotIn("R5", found(html))

    def test_r5_dir_scoped_physical_is_intentional(self):
        html = page(f"<p>{AR}</p>",
                    css="body{font-family:'Cairo'}[dir='ltr'] .x{margin-left:1rem}")
        self.assertNotIn("R5", found(html))

    def test_r5_inline_style(self):
        html = page(f"<p style='padding-left:1rem'>{AR}</p>")
        self.assertIn("R5", found(html))

    def test_r6_no_arabic_font(self):
        html = page(f"<p>{AR}</p>", css="body{font-family:Georgia,serif}")
        self.assertEqual(severities(html, "R6"), {"متوسط"})

    def test_r6_system_font_is_notice_not_medium(self):
        html = page(f"<p>{AR}</p>", css="body{font-family:Arial,Helvetica,sans-serif}")
        self.assertEqual(severities(html, "R6"), {"تنبيه"})

    def test_r6_no_font_family(self):
        self.assertIn("R6", found(page(f"<p>{AR}</p>", css="body{color:#111}")))

    def test_r6_font_shorthand(self):
        html = page(f"<p>{AR}</p>", css="body{font:16px/1.6 Cairo,sans-serif}")
        self.assertNotIn("R6", found(html))


class TestExternalCss(unittest.TestCase):
    def test_local_stylesheet_scanned(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "site.css").write_text(
                "body{font-family:Georgia;margin-left:2rem}", encoding="utf-8")
            html = page(f"<h1>{AR}</h1>", css="",
                        head_extra='<link rel="stylesheet" href="site.css">')
            result = audit(html, base_dir=d)
            got = {f["rule"] for f in result["findings"]}
            self.assertIn("R5", got)
            self.assertIn("R6", got)
            self.assertEqual(result["stats"]["css_scanned"], ["site.css"])

    def test_remote_stylesheet_declared_unscanned_never_fetched(self):
        html = page(f"<h1>{AR}</h1>", css="",
                    head_extra='<link rel="stylesheet" href="https://example.invalid/x.css">')
        result = audit(html, base_dir="/tmp")
        self.assertEqual(result["stats"]["css_scanned"], [])
        self.assertEqual(len(result["stats"]["css_unscanned"]), 1)

    def test_missing_local_stylesheet_declared(self):
        with tempfile.TemporaryDirectory() as d:
            html = page(f"<h1>{AR}</h1>",
                        head_extra='<link rel="stylesheet" href="nope.css">')
            result = audit(html, base_dir=d)
            self.assertEqual(len(result["stats"]["css_unscanned"]), 1)


class TestForms(unittest.TestCase):
    def test_unlabeled_placeholder_only_is_critical(self):
        html = page(f"<h1>{AR}</h1><input type='tel' placeholder='الهاتف'>")
        self.assertIn("حرج", severities(html, "R7"))

    def test_labelled_wrapped_and_for_pass(self):
        html = page(f"<h1>{AR}</h1><label>الهاتف <input type='tel' dir='ltr' "
                    f"autocomplete='tel'></label>"
                    f"<label for='e'>البريد</label>"
                    f"<input id='e' type='email' dir='ltr' autocomplete='email'>")
        self.assertNotIn("R7", found(html))

    def test_email_inheriting_rtl_flagged(self):
        html = page(f"<h1>{AR}</h1><label for='e'>البريد</label>"
                    f"<input id='e' type='email' autocomplete='email'>")
        self.assertIn("R7", found(html))

    def test_hidden_and_submit_ignored(self):
        html = page(f"<h1>{AR}</h1><input type='hidden' name='x'>"
                    f"<input type='submit' value='إرسال'>")
        self.assertNotIn("R7", found(html))


class TestNames(unittest.TestCase):
    def test_img_without_alt(self):
        self.assertIn("R8", found(page(f"<h1>{AR}</h1><img src='x.png'>")))

    def test_decorative_empty_alt_passes(self):
        self.assertNotIn("R8", found(page(f"<h1>{AR}</h1><img src='x.png' alt=''>")))

    def test_icon_only_button_is_critical(self):
        html = page(f"<h1>{AR}</h1><button><svg></svg></button>")
        self.assertIn("حرج", severities(html, "R8"))

    def test_arabic_aria_label_passes_latin_flagged(self):
        ok = page(f"<h1>{AR}</h1><button aria-label='إغلاق'><svg></svg></button>")
        self.assertNotIn("R8", found(ok))
        bad = page(f"<h1>{AR}</h1><button aria-label='Close'><svg></svg></button>")
        self.assertIn("R8", found(bad))

    def test_vague_link(self):
        self.assertIn("R8", found(page(f"<h1>{AR}</h1><a href='/x'>اضغط هنا</a>")))

    def test_descriptive_link_passes(self):
        self.assertNotIn("R8", found(
            page(f"<h1>{AR}</h1><a href='/x'>شروط التسجيل كاملة</a>")))

    def test_broken_aria_reference(self):
        html = page(f"<h1>{AR}</h1><button aria-labelledby='missing'>زر</button>")
        self.assertIn("R8", found(html))


class TestStructureAndZoom(unittest.TestCase):
    def test_heading_skip(self):
        self.assertIn("R9", found(page(f"<h1>{AR}</h1><h3>قسم</h3>")))

    def test_missing_title(self):
        self.assertIn("R9", found(page(f"<h1>{AR}</h1>", title="")))

    def test_positive_tabindex(self):
        self.assertIn("R9", found(page(f"<h1>{AR}</h1><div tabindex='2'>x</div>")))

    def test_table_without_th(self):
        html = page(f"<h1>{AR}</h1><table><tr><td>أ</td></tr><tr><td>ب</td></tr></table>")
        self.assertIn("R9", found(html))

    def test_table_with_th_passes(self):
        html = page(f"<h1>{AR}</h1><table><tr><th scope='col'>أ</th></tr>"
                    f"<tr><td>ب</td></tr></table>")
        self.assertNotIn("R9", found(html))

    def test_zoom_blocked_is_critical(self):
        html = page(f"<h1>{AR}</h1>", head_extra=
                    '<meta name="viewport" content="width=device-width, user-scalable=no">')
        self.assertIn("حرج", severities(html, "R10"))

    def test_outline_none_without_focus_alternative(self):
        html = page(f"<h1>{AR}</h1>", css="body{font-family:Cairo}*:focus{outline:none}")
        self.assertIn("R10", found(html))

    def test_outline_none_with_focus_alternative_passes(self):
        html = page(f"<h1>{AR}</h1>",
                    css="body{font-family:Cairo}a{outline:none}"
                        "a:focus-visible{outline:2px solid teal}")
        self.assertNotIn("R10", found(html))

    def test_every_finding_has_fix(self):
        for f in audit_file(SAMPLES / "bad.html")["findings"]:
            self.assertTrue(f["fix"] and f["detail"] and f["severity"])


class TestMalformedNumericAttrs(unittest.TestCase):
    """قيم سمات مشوهة رقميًا (مجسّات 2026-12-26): لا انهيار ولا تخمين؛
    المتصفح يتجاهلها فتُتجاهل، دون إخفاء نتيجة حقيقية مجاورة."""

    def test_tabindex_superscript_digit_no_crash_no_finding(self):
        # "²".isdigit() صحيحة في Python لكن int() يفشل؛ والمتصفح يتجاهلها
        html = page(f"<h1>{AR}</h1><div tabindex='²'>x</div>")
        self.assertNotIn("R9", found(html))

    def test_tabindex_arabic_indic_digit_ignored_like_browser(self):
        # HTML لا يقبل إلا أرقام ASCII في tabindex؛ ٢ لا أثر لها فعليًا
        html = page(f"<h1>{AR}</h1><div tabindex='٢'>x</div>")
        self.assertNotIn("R9", found(html))

    def test_malformed_tabindex_does_not_hide_real_positive(self):
        html = page(f"<h1>{AR}</h1><div tabindex='²'>x</div>"
                    f"<div tabindex='3'>y</div>")
        self.assertIn("R9", found(html))

    def test_maximum_scale_malformed_no_crash_no_finding(self):
        for value in ("1.2.3", ".", "1..5", "abc"):
            html = page(f"<h1>{AR}</h1>", head_extra=
                        f'<meta name="viewport" content="width=device-width, '
                        f'maximum-scale={value}">')
            self.assertNotIn("R10", found(html), value)

    def test_malformed_maximum_scale_does_not_hide_user_scalable_no(self):
        html = page(f"<h1>{AR}</h1>", head_extra=
                    '<meta name="viewport" content="width=device-width, '
                    'user-scalable=no, maximum-scale=1.2.3">')
        self.assertIn("حرج", severities(html, "R10"))

    def test_maximum_scale_real_values_unchanged(self):
        low = page(f"<h1>{AR}</h1>", head_extra=
                   '<meta name="viewport" content="width=device-width, '
                   'maximum-scale=1.0">')
        self.assertIn("حرج", severities(low, "R10"))
        ok = page(f"<h1>{AR}</h1>", head_extra=
                  '<meta name="viewport" content="width=device-width, '
                  'maximum-scale=5">')
        self.assertNotIn("R10", found(ok))


class TestDirAutoEffectiveDirection(unittest.TestCase):
    """dir=auto يحسمه المتصفح بأول حرف قوي الاتجاه في النص، لا حرفيًا:
    عربي الأول يعني RTL فعليًا (لا R2 كاذب، وحقل البريد يرث RTL فيُعلَّم
    R7)، ولاتيني الأول يعني LTR فعليًا فيبقى R2 حرجًا صادقًا."""

    EMAIL = ("<label for='e'>البريد</label>"
             "<input id='e' type='email' autocomplete='email'>")

    def test_auto_arabic_first_no_false_r2(self):
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar" dir="auto"')
        self.assertNotIn("R2", found(html))

    def test_auto_arabic_first_email_inherits_rtl_flagged_r7(self):
        html = page(f"<h1>{AR}</h1>{self.EMAIL}", attrs='lang="ar" dir="auto"')
        got = found(html)
        self.assertNotIn("R2", got)
        self.assertIn("متوسط", severities(html, "R7"))

    def test_auto_arabic_first_email_with_ltr_or_auto_passes(self):
        for d in ("ltr", "auto"):
            html = page(f"<h1>{AR}</h1><label for='e'>البريد</label>"
                        f"<input id='e' type='email' dir='{d}' "
                        f"autocomplete='email'>",
                        attrs='lang="ar" dir="auto"')
            self.assertNotIn("R7", found(html), d)
            self.assertNotIn("R2", found(html), d)

    def test_auto_latin_first_still_critical_r2(self):
        # أول حرف قوي لاتيني: المتصفح يحسم LTR رغم غلبة العربية بعده
        html = page(f"<p>Welcome</p><h1>{AR} {AR}</h1>{self.EMAIL}",
                    attrs='lang="ar" dir="auto"')
        self.assertIn("حرج", severities(html, "R2"))
        # والحقل يرث LTR الفعلي فلا R7 اتجاه — الاتساق لا الازدواج
        self.assertNotIn("R7", found(html))

    def test_dir_ltr_arabic_still_critical_r2(self):
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar" dir="ltr"')
        self.assertIn("حرج", severities(html, "R2"))

    def test_auto_weak_chars_first_skipped_to_arabic(self):
        # أرقام وترقيم أولًا ليست قوية الاتجاه؛ الحسم لأول حرف قوي بعده
        html = page(f"<p>123 +212 — (2026)</p><h1>{AR}</h1>{self.EMAIL}",
                    attrs='lang="ar" dir="auto"')
        self.assertNotIn("R2", found(html))
        self.assertIn("R7", found(html))

    def test_auto_first_strong_script_classes(self):
        # عبري (R) أولًا يحسم RTL، ويوناني (L) أولًا يحسم LTR كاللاتيني
        he = page(f"<p>שלום</p><h1>{AR} {AR}</h1>", attrs='lang="ar" dir="auto"')
        self.assertNotIn("R2", found(he))
        el = page(f"<p>Καλημέρα</p><h1>{AR} {AR}</h1>", attrs='lang="ar" dir="auto"')
        self.assertIn("R2", found(el))

    def test_auto_skips_isolated_subtrees(self):
        # نص داخل dir=ltr أو <bdi> لا يحسم اتجاه الصفحة عند المتصفح
        for first in ("<span dir='ltr'>Welcome</span>", "<bdi>Welcome</bdi>"):
            html = page(f"{first}<h1>{AR}</h1>", attrs='lang="ar" dir="auto"')
            self.assertNotIn("R2", found(html), first)

    def test_auto_no_strong_char_defaults_ltr_at_root(self):
        # أرقام عربية مشرقية فقط: لا حرف قوي، فالافتراضي عند الجذر LTR
        html = page("<p>" + "١٢٣٤٥٦٧٨٩٠ " * 4 + "</p>",
                    attrs='lang="ar" dir="auto"')
        self.assertIn("R2", found(html))
        self.assertEqual(audit(html)["stats"]["effective_dir"], "ltr")

    def test_effective_dir_reported_in_stats(self):
        ar_first = page(f"<h1>{AR}</h1>", attrs='lang="ar" dir=" AUTO "')
        self.assertEqual(audit(ar_first)["stats"]["effective_dir"], "rtl")
        self.assertNotIn("R2", found(ar_first))
        rtl = page(f"<h1>{AR}</h1>", attrs='lang="ar" dir="rtl"')
        self.assertEqual(audit(rtl)["stats"]["effective_dir"], "rtl")


class TestBodyDirInheritance(unittest.TestCase):
    """الاتجاه الفعلي للمحتوى يُورث من أقرب سلف معلن: dir على <body>
    يحكم المحتوى ويتقدم على <html> (هكذا المتصفح). كان الفحص يقرأ
    <html> وحده: body rtl إنذار R2 حرج كاذب وفوات R7، وhtml rtl مع
    body ltr فوات R2، وdir على body يكتم R3/R4 كأنه عزل مقطع."""

    EMAIL = ("<label for='e'>البريد</label>"
             "<input id='e' type='email' autocomplete='email'>")

    def bpage(self, body_inner, html_attrs='lang="ar"', body_attrs=""):
        return (f"<html {html_attrs}><head><title>صفحة عربية للاختبار</title>"
                f"<style>body{{font-family:'Noto Naskh Arabic',sans-serif}}"
                f"</style></head><body {body_attrs}><main>{body_inner}"
                f"</main></body></html>")

    def test_body_rtl_no_false_r2(self):
        html = self.bpage(f"<h1>{AR}</h1>", body_attrs='dir="rtl"')
        self.assertNotIn("R2", found(html))
        stats = audit(html)["stats"]
        self.assertEqual(stats["effective_dir"], "rtl")
        self.assertEqual(stats["dir_source"], "body")

    def test_body_rtl_email_inherits_rtl_flagged_r7(self):
        html = self.bpage(f"<h1>{AR}</h1>{self.EMAIL}", body_attrs='dir="rtl"')
        self.assertNotIn("R2", found(html))
        self.assertIn("متوسط", severities(html, "R7"))

    def test_body_rtl_overrides_html_ltr(self):
        html = self.bpage(f"<h1>{AR}</h1>", html_attrs='lang="ar" dir="ltr"',
                          body_attrs='dir="rtl"')
        self.assertNotIn("R2", found(html))

    def test_body_ltr_overrides_html_rtl_still_critical_r2(self):
        html = self.bpage(f"<h1>{AR}</h1>{self.EMAIL}",
                          html_attrs='lang="ar" dir="rtl"',
                          body_attrs='dir="ltr"')
        self.assertIn("حرج", severities(html, "R2"))
        # الحقل يرث LTR الفعلي فلا R7 اتجاه — الاتساق لا الازدواج
        self.assertNotIn("R7", found(html))

    def test_body_auto_arabic_first_no_r2_email_r7(self):
        html = self.bpage(f"<h1>{AR}</h1>{self.EMAIL}", body_attrs='dir="auto"')
        self.assertNotIn("R2", found(html))
        self.assertIn("R7", found(html))

    def test_body_auto_latin_first_still_critical_r2(self):
        html = self.bpage(f"<p>Welcome</p><h1>{AR} {AR}</h1>",
                          body_attrs='dir="auto"')
        self.assertIn("حرج", severities(html, "R2"))

    def test_body_rtl_overrides_html_auto_latin_first(self):
        html = self.bpage(f"<p>Welcome</p><h1>{AR} {AR}</h1>",
                          html_attrs='lang="ar" dir="auto"',
                          body_attrs='dir="rtl"')
        self.assertNotIn("R2", found(html))

    def test_body_auto_overrides_html_rtl_latin_first(self):
        html = self.bpage(f"<p>Welcome</p><h1>{AR} {AR}</h1>",
                          html_attrs='lang="ar" dir="rtl"',
                          body_attrs='dir="auto"')
        self.assertIn("حرج", severities(html, "R2"))

    def test_invalid_body_dir_falls_back_to_html(self):
        # قيمة dir غير صالحة يتجاهلها المتصفح فيرث من <html>
        html = self.bpage(f"<h1>{AR}</h1>", html_attrs='lang="ar" dir="rtl"',
                          body_attrs='dir="sideways"')
        self.assertNotIn("R2", found(html))
        self.assertEqual(audit(html)["stats"]["dir_source"], "html")
        bare = self.bpage(f"<h1>{AR}</h1>", body_attrs='dir="sideways"')
        self.assertIn("R2", found(bare))

    def test_body_dir_does_not_suppress_r3_r4(self):
        # dir على body اتجاه صفحة لا عزل مقطع: الهاتف والمقطع اللاتيني
        # بترقيم ملاصق يبقيان معرّضين كما في html dir=rtl تمامًا
        html = self.bpage(
            f"<h1>{AR}</h1><p>{AR} اتصل +212 6 12 34 56 78 عبر "
            f"Digital-Portal/2 الآن</p>", body_attrs='dir="rtl"')
        got = found(html)
        self.assertNotIn("R2", got)
        self.assertIn("R3", got)
        self.assertIn("R4", got)

    def test_second_body_tag_dir_merged_like_browser(self):
        html = (f"<html lang='ar'><head><title>صفحة عربية</title>"
                f"<style>body{{font-family:Cairo}}</style></head>"
                f"<body><body dir='rtl'><main><h1>{AR}</h1></main>"
                f"</body></html>")
        self.assertNotIn("R2", found(html))

    def test_css_direction_inline_body_rtl_no_false_r2(self):
        # كان حدًا معلنًا: direction:rtl في style على body كانت تطلق
        # R2 حرجًا كاذبًا رغم أن المتصفح يعرض الصفحة RTL فعلًا
        html = self.bpage(f"<h1>{AR}</h1>", body_attrs='style="direction:rtl"')
        self.assertNotIn("R2", found(html))
        self.assertEqual(audit(html)["stats"]["effective_dir"], "rtl")

    def test_css_direction_stylesheet_html_and_root(self):
        for css in ("html{direction:rtl}", ":root{direction:rtl}",
                    "body{direction:rtl}"):
            html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                        css=css + "body{font-family:'Noto Naskh Arabic'}")
            self.assertNotIn("R2", found(html), css)

    def test_css_ltr_overrides_dir_rtl_still_r2(self):
        # CSS المؤلف تتقدم على dir: صفحة dir=rtl بقاعدة ltr معروضة
        # LTR فعلًا، فالإنذار صحيح ويُسمّي مصدره
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar" dir="rtl"',
                    css="html{direction:ltr}"
                        "body{font-family:'Noto Naskh Arabic'}")
        result = audit(html)
        self.assertIn("R2", {f["rule"] for f in result["findings"]})
        title = [f["title"] for f in result["findings"]
                 if f["rule"] == "R2"][0]
        self.assertIn("CSS", title)

    def test_body_css_ltr_overrides_html_rtl(self):
        html = self.bpage(f"<h1>{AR}</h1>",
                          html_attrs='lang="ar" dir="rtl"',
                          body_attrs='style="direction:ltr"')
        self.assertIn("R2", found(html))

    def test_body_dir_rtl_overrides_html_css_ltr(self):
        # dir على body تعيّن اتجاه body نفسه فتتقدم على موروث html
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css="html{direction:ltr}"
                        "body{font-family:'Noto Naskh Arabic'}")
        html = html.replace("<body>", '<body dir="rtl">')
        self.assertNotIn("R2", found(html))

    def test_css_direction_in_media_query_does_not_resolve(self):
        # direction مشروطة بعرض الشاشة لا تحسم اتجاه الصفحة
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css="@media (max-width:600px){body{direction:rtl}}"
                        "body{font-family:'Noto Naskh Arabic'}")
        self.assertIn("R2", found(html))

    def test_css_direction_class_selector_not_page_direction(self):
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css=".wrap{direction:rtl}"
                        "body{font-family:'Noto Naskh Arabic'}")
        self.assertIn("R2", found(html))

    def test_css_important_beats_inline_and_later_rule_wins(self):
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css="body{direction:rtl !important}"
                        "body{font-family:'Noto Naskh Arabic'}")
        html = html.replace("<body>", '<body style="direction:ltr">')
        self.assertNotIn("R2", found(html))
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css="html{direction:rtl}html{direction:ltr}"
                        "body{font-family:'Noto Naskh Arabic'}")
        self.assertIn("R2", found(html))

    def test_css_rtl_email_field_r7(self):
        # الاتجاه الفعلي من CSS يحكم R7 أيضًا: حقل بريد يرث RTL
        html = self.bpage(
            f"<h1>{AR}</h1><label for='e'>البريد</label>"
            "<input id='e' type='email' autocomplete='email'>",
            body_attrs='style="direction:rtl"')
        self.assertIn("R7", found(html))

    def test_css_specificity_html_body_and_root(self):
        # خصوصية أعلى تفوز ولو جاءت أولًا: تفويت R2 هو الأسوأ
        for css in ("html body{direction:ltr}body{direction:rtl}",
                    "html:root{direction:ltr}:root{direction:rtl}",
                    ":root{direction:ltr}html{direction:rtl}"):
            html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                        css=css + "body{font-family:'Noto Naskh Arabic'}")
            self.assertIn("R2", found(html), css)

    def test_css_important_inside_block_and_spaced(self):
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css="body{direction:ltr !important;direction:rtl}"
                        "body{font-family:'Noto Naskh Arabic'}")
        self.assertIn("R2", found(html))
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css="body{direction:rtl ! important}"
                        "body{font-family:'Noto Naskh Arabic'}")
        self.assertNotIn("R2", found(html))

    def test_css_layer_loses_to_unlayered(self):
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css="body{direction:ltr}"
                        "@layer{body{direction:rtl}}"
                        "body{font-family:'Noto Naskh Arabic'}")
        self.assertIn("R2", found(html))
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css="@layer{body{direction:rtl}}"
                        "body{font-family:'Noto Naskh Arabic'}")
        self.assertNotIn("R2", found(html))

    def test_css_comments_and_brace_in_string(self):
        html = self.bpage(f"<h1>{AR}</h1>",
                          body_attrs='style="/*x*/direction:rtl"')
        self.assertNotIn("R2", found(html))
        html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                    css='body{content:"}";direction:rtl}'
                        "body{font-family:'Noto Naskh Arabic'}")
        self.assertNotIn("R2", found(html))

    def test_print_stylesheet_does_not_resolve_direction(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "print.css").write_text("body{direction:rtl}")
            html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                        head_extra='<link rel="stylesheet" '
                                   'href="print.css" media="print">')
            self.assertIn("R2", found(html, base_dir=root))

    def test_external_css_document_order(self):
        # رابط قبل <style>: المضمّن اللاحق يفوز؛ وبعده: الخارجي يفوز
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.css").write_text("body{direction:ltr}")
            link = '<link rel="stylesheet" href="a.css">'
            html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                        css="body{direction:rtl}"
                            "body{font-family:'Noto Naskh Arabic'}",
                        head_extra=link)
            self.assertNotIn("R2", found(html, base_dir=root))
            html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                        css="body{font-family:'Noto Naskh Arabic'}")
            html = html.replace("</head>", link + "</head>")
            html = html.replace(
                "body{font-family:'Noto Naskh Arabic'}",
                "body{direction:rtl;font-family:'Noto Naskh Arabic'}")
            self.assertIn("R2", found(html, base_dir=root))

    def test_imported_css_before_importer(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "base.css").write_text("body{direction:ltr}")
            (root / "main.css").write_text(
                '@import "base.css";body{direction:rtl}')
            html = page(f"<h1>{AR}</h1>", attrs='lang="ar"',
                        css="body{font-family:'Noto Naskh Arabic'}",
                        head_extra='<link rel="stylesheet" '
                                   'href="main.css">')
            self.assertNotIn("R2", found(html, base_dir=root))


if __name__ == "__main__":
    unittest.main()
