"""الشات: انت بتكتب، الموظف المختار بيخطط، انت بتوافق، وهو بينفذ.

v5: الافتراضي بقى واجهة في المتصفح (nexora.webui). الطرفية القديمة زي ما هي
بس بأمر --cli، وبوت تليجرام زي ما هو بـ --telegram.
"""
import sys

from . import actions, arabic, deps, liveconfig, providers, roles, speak, tls, turn
from .actions import SANDBOX_DIR, TOOLS
from .config import Config
from .executor import run_plan

BANNER = """======================================
  نيكسورا — مساعدك الشخصي
  اكتب أمرك واضغط Enter.
  اكتب "خروج" أو exit عشان تقفل.
  اكتب "أدوات" عشان تشوف إمكانياته.
  اكتب "الموظفين" عشان تختار موظف (٩ موظفين شغالين: نيكسورا، باحث، مبرمج،
  إيطالي، صانع محتوى، موظف شغل، مدرب جيم، سكرتير، مصمم).
  اكتب "المزودين" عشان تغيّر المزود أو الموديل.
  التحديث يدوي: اقفل نيكسورا، فك ضغط النسخة الجديدة في فولدر جديد، وشغّله من هناك.
  للتحكم من الموبايل: شغّل run_telegram.bat
======================================"""

HELP_HINT = (
    "مفيش مفتاح API متظبط. افتح ملف .env اللي جنب المشروع وحط مفتاحك "
    "(الخطوات في README_AR.md)، وبعدها شغّل البرنامج تاني."
)

PROVIDER_WORDS = {"المزودين", "مزودين", "المزود", "/providers", "/provider", "providers"}
MODEL_WORDS = {"الموديل", "موديل", "/model", "models"}
ROLE_WORDS = {"الموظفين", "موظفين", "الموظف", "/roles", "/role", "roles", "employees"}


def _said(user_text, words):
    """مقارنة أوامر متسامحة: «ادوات» = «أدوات»، ومن غير تشكيل ولا شدّة."""
    return arabic.clean(user_text) in {arabic.clean(word) for word in words}


def show_tools():
    print("الأدوات اللي نيكسورا يقدر يستخدمها:")
    for name, meta in TOOLS.items():
        lock = "بيستأذنك الأول" if not meta["safe"] else "بيتعمل فورًا"
        print(f"  - {name}: {meta['desc']} ({lock})")


def show_providers(config):
    print("\nالمزودين:")
    auto = " ✅" if str(getattr(config, "mode", "manual")) == "auto" else ""
    print(f"  0. تلقائي — حسب نوع المهمة{auto}")
    for i, (name, spec) in enumerate(providers.PROVIDERS.items(), start=1):
        ready = providers.is_ready(name, config)
        active = " ✅" if name == config.provider else ""
        state = "متظبط" if ready else "ناقص مفتاح"
        print(f"  {i}. {spec.label} — {state}{active}")
    print(f"\nالحالي: {providers.status_line(config)}")
    print("اكتب رقم المزود عشان تختاره، أو 0 للتلقائي (أو Enter عشان ترجع).")


def show_models(config, name):
    found = providers.models(name, config)
    if name == "openrouter" and not found:
        print("معرفتش أجيب قايمة موديلات OpenRouter دلوقتي (النت؟). اكتب اسم الموديل بنفسك.")
    for i, model in enumerate(found, start=1):
        mark = " ✅" if name == config.provider and model == config.model else ""
        print(f"  {i}. {model}{mark}")
    if found:
        print("اكتب رقم الموديل، أو اكتب اسم موديل تاني بنفسك (Enter عشان ترجع).")
    else:
        print("اكتب اسم الموديل (Enter عشان ترجع).")


def pick_provider(config):
    names = list(providers.PROVIDERS)
    show_providers(config)
    choice = input("رقم المزود: ").strip()
    if not choice:
        return
    if choice == "0":
        config.use_auto()
        print("\nتمام. رجعت للتلقائي: نيكسورا بيختار المزود والموديل حسب نوع المهمة.")
        print(f"(الخريطة في routing.json — تعدّلها بالنوت باد في أي وقت)")
        return
    if not choice.isdigit() or not (1 <= int(choice) <= len(names)):
        print("رقم مش موجود.")
        return
    name = names[int(choice) - 1]
    spec = providers.PROVIDERS[name]
    if not providers.is_ready(name, config):
        print(f"\n{spec.label} لسه محتاج مفتاح:")
        print(f"  - صفحة المفاتيح: {spec.signup_url}")
        print(f"  - {spec.key_steps}")
        if spec.needs_account_id:
            print("  - وحط CLOUDFLARE_ACCOUNT_ID في .env كمان.")
        print(f"  - الخطة المجانية: {spec.free_tier}")
        print("\n(هختار المزود وأحفظه، وبس تحط المفتاح في .env هيشتغل.)")
    print(f"\nموديلات {spec.label}:")
    show_models(config, name)
    model_choice = input("رقم أو اسم الموديل (Enter = الافتراضي): ").strip()
    found = providers.models(name, config)
    if not model_choice:
        model = providers.default_model(name, config)
    elif model_choice.isdigit() and 1 <= int(model_choice) <= len(found):
        model = found[int(model_choice) - 1]
    else:
        model = model_choice
    chosen, model = config.use(name, model)
    print(f"\nتمام. المزود بقى: {providers.label(chosen)} — الموديل: {model or 'لسه مش متحدد'}")


def pick_model(config):
    name = config.provider
    print(f"\nالمزود الحالي: {providers.label(name)} — الموديل: {config.model or 'مش متحدد'}")
    show_models(config, name)
    choice = input("رقم أو اسم الموديل: ").strip()
    if not choice:
        return
    found = providers.models(name, config)
    if choice.isdigit() and 1 <= int(choice) <= len(found):
        model = found[int(choice) - 1]
    else:
        model = choice
    _, model = config.use(name, model)
    print(f"تمام. الموديل بقى: {model}")


def pick_role(router):
    router.reload()  # لو عدّلت roles.json وهو شغال، التغيير يبان على طول
    print("\n" + router.describe())
    print("\nاكتب رقم الموظف أو اسمه (Enter عشان ترجع).")
    choice = input("الموظف: ").strip()
    if not choice:
        return
    all_roles = router.all_roles()
    role = None
    if choice.isdigit() and 1 <= int(choice) <= len(all_roles):
        role = all_roles[int(choice) - 1]
    else:
        for candidate in all_roles:
            if choice in {candidate.id, candidate.name}:
                role = candidate
                break
    if role is None:
        print("مفيش موظف بالاسم ده.")
        return
    router.switch(role.id)
    print(f"\nتمام. الموظف الحالي: {role.title}")
    print(f"(محادثته لوحدها — كلامك معاه مش بيوصل لباقي الموظفين)")


def parse_args(config):
    """--provider و --model و --role و --providers (لعرض الحالة والخروج)."""
    args = sys.argv[1:]
    if "--providers" in args or "--list-providers" in args:
        print(providers.describe(config))
        sys.exit(0)
    if "--provider" in args:
        idx = args.index("--provider")
        if idx + 1 < len(args) and args[idx + 1].strip().lower() in {"auto", "تلقائي"}:
            config.use_auto()
            print("التوجيه التلقائي شغال: كل نوع مهمة بيروح للمزود الأنسب (routing.json).")
            return
        if idx + 1 < len(args):
            name = args[idx + 1]
            model = None
            if "--model" in args:
                midx = args.index("--model")
                if midx + 1 < len(args):
                    model = args[midx + 1]
            try:
                config.use(name, model)
            except ValueError as exc:
                print(exc)
                sys.exit(1)
    elif "--model" in args:
        idx = args.index("--model")
        if idx + 1 < len(args):
            config.use(config.provider, args[idx + 1])


def run_step(plan):
    """خطوة واحدة في الطرفية: ننفذ الخطة (بالموافقة) ونرجّع النتايج للموديل."""
    records = []
    say, results = run_plan(
        plan,
        confirm=lambda msg: input(msg),
        on_result=lambda tool, args, text: records.append((tool, args, text)),
    )
    return {"say": say, "results": results, "records": records}


def show_step(say, results):
    if say:
        print(f"نيكسورا: {say}")
    for r in results:
        for line in r.splitlines():
            print(f"  │ {line}")


def main():
    config = Config()
    parse_args(config)

    # شهادات النظام قبل أي اتصال HTTPS (المزودين، تليجرام، رسالة الصبح).
    trust = tls.enable_system_trust()

    if "--telegram" in sys.argv:
        from .telegram import serve

        serve(config)
        return

    if "--cli" in sys.argv:
        run_cli(config, trust)
        return

    from .webui import serve as serve_web

    if not providers.available(config):
        print(HELP_HINT)
        print(providers.describe(config))
    print(f"(الشهادات: {tls.trust_label(trust)})")
    port = flag_value("--port", "8765")
    try:
        port = int(port)
    except ValueError:
        port = 8765
    serve_web(config, port=port, open_browser="--no-browser" not in sys.argv)


def flag_value(name, default=None):
    """قيمة flag من سطر الأوامر، أو default."""
    args = sys.argv[1:]
    if name in args:
        idx = args.index(name)
        if idx + 1 < len(args):
            return args[idx + 1]
    return default


def _offer_missing_packages(config):
    """5.11a: لو مكتبة ناقصة، بنقول اسمها والأمر بس.

    البرنامج مش بيسطّب حاجة بنفسه في النسخة دي (مفيش تسطيب من جوه البرنامج).
    """
    note = deps.message()
    if not note:
        return
    print(note)
    print(
        "لتسطيبهم: افتح الطرفية في فولدر نيكسورا واكتب الأمر ده بنفسك:\n"
        "  pip install -r requirements.txt"
    )


def run_cli(config, trust=""):
    """الطرفية القديمة (python -m nexora --cli) — زي v4.2 بالظبط."""
    if not providers.available(config):
        print(HELP_HINT)
        print("المزودين المتاحين:")
        print(providers.describe(config))
        sys.exit(1)

    SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    router = roles.Router(config)
    actions.configure(config, router, notifier=lambda text: print(text, flush=True))

    if "--role" in sys.argv:
        idx = sys.argv.index("--role")
        if idx + 1 < len(sys.argv):
            try:
                router.switch(sys.argv[idx + 1])
            except ValueError as exc:
                print(exc)
                sys.exit(1)

    # تعديل roles.json/routing.json بيشتغل وانت شغال (مفيش إنبوكس في النسخة دي).
    live = liveconfig.LiveConfig(router)
    live.start()
    # 5.11: مفيش إنبوكس تحديثات ومفيش تحديث من جوه البرنامج. التحديث يدوي.
    print("(التحديث في النسخة دي يدوي: مفيش إنبوكس ولا تحديث من جوه البرنامج)")

    print(BANNER)
    print(f"(الموظف: {router.role().title} — المزود: {providers.status_line(config)})")
    _offer_missing_packages(config)
    # 5.4: فولدر الصوت بيتنضّف مرة عند التشغيل (بيسيب أحدث ٢٠ ملف بس).
    try:
        speak.startup_prune(config=config)
    except Exception:
        pass
    # 5.11a: اللقطات بنفس سياسة الصوت (أحدث ٢٠، والأقدم من ساعة بيتشال).
    try:
        actions.startup_prune_screenshots()
    except Exception:
        pass
    # 5.6: المنبّهات المحفوظة بترجع شغالة، واللي فات موعده بينبّه على طول.
    try:
        actions.start_timers()
    except Exception:
        pass
    print(f"(ملفاتك بتتحفظ في: {SANDBOX_DIR})")
    if trust:
        print(f"(الشهادات: {tls.trust_label(trust)})")

    while True:
        try:
            user_text = input(f"\n[{router.role().name}] أنت: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nنيكسورا: مع السلامة!")
            break
        if not user_text:
            continue
        if user_text.lower() in {"exit", "quit", "خروج", "اقفل"}:
            print("نيكسورا: مع السلامة!")
            break
        if _said(user_text, {"أدوات", "ادوات", "tools", "/help", "مساعدة"}):
            show_tools()
            continue
        if _said(user_text, ROLE_WORDS):
            pick_role(router)
            continue
        if _said(user_text, PROVIDER_WORDS):
            pick_provider(config)
            continue
        if _said(user_text, MODEL_WORDS):
            pick_model(config)
            continue

        try:
            turn.run_turn(router, user_text, execute=run_step, on_progress=show_step)
        except Exception as exc:
            print(f"نيكسورا: {exc}")
            continue


if __name__ == "__main__":
    main()
