"""Self-contained run dashboard for the Economic & Financial Legerdemain fork.

Usage:
    py tools/ld_run_report.py <run_or_log> <out.html> [--until 1847.12] [--data <out.json>]
                              [--base <data.json>] [--profile <profile.csv>] [--title T]
    py tools/ld_run_report.py --from-data <data.json> <out.html> [--base <data.json>]
                              [--profile <profile.csv>] [--title T]

Accepts either a run directory (eflog.txt, normalized/eflog.txt, debug.log, error*.log, game*.log)
or a direct path to eflog.txt / debug.log. Supports both legacy logs and commit 95791243+ telemetry
(EFW|all base_rate/ib_rate/rate_src/std/liab_conv/res_conv, EFJ|bank_book bonds/inc_month/exp/woff,
EFK|branch_month, EFU|dep assets/debt/equity/units/inc/exp/pnl/arb, EFD|xch_month
fund_arb/bid_vol/ask_vol/freeze, and EFF| gross monthly asset flows).
"""
import base64
import csv
import glob
import json
import math
import os
import re
import sys
import zlib
from collections import defaultdict

MON = {
    'января': 1, 'февраля': 2, 'марта': 3, 'апреля': 4, 'мая': 5, 'июня': 6,
    'июля': 7, 'августа': 8, 'сентября': 9, 'октября': 10, 'ноября': 11, 'декабря': 12,
    'January': 1, 'February': 2, 'March': 3, 'April': 4, 'May': 5, 'June': 6,
    'July': 7, 'August': 8, 'September': 9, 'October': 10, 'November': 11, 'December': 12,
}
DATE_RE = re.compile(r'(\w+) (\d+), (\d{4})')
EF_RE = re.compile(r'(EF[A-Z]\|.+)')
TIME_RE = re.compile(r'\[(\d{2}):(\d{2}):(\d{2})\]')

GOLD_U, SILVER_U = 100.0, 775.0
QUICK_TAGS = ['GBR', 'FRA', 'RUS', 'PRU', 'AUS', 'USA', 'CHI', 'SWI']

REST_KEYS = {
    'b_rest': 'касса предприятий',
    'pool_rest': 'банки и пул',
    'abr_rest': 'заграница',
    'tr_rest': 'казна',
    'cbm_rest': 'ЦБ',
    'pop_rest': 'наличные населения',
    'dep_rest': 'вклады населения',
}

GENERIC = {
    'респу', 'корол', 'импер', 'восст', 'радик', 'народ', 'социа', 'федер', 'конфе', 'княже', 'герцо', 'султа',
    'ханст', 'держа', 'госуд', 'компа', 'терри', 'колон', 'прови', 'союзн', 'объед', 'соеди', 'демок', 'совет',
    'комму', 'рабоч', 'вольн', 'свобо', 'север', 'южная', 'южный', 'запад', 'восто', 'верхн', 'нижня',
    'вели', 'велик', 'новая', 'новый', 'транс', 'либер', 'консе', 'крест', 'аболи', 'рабов', 'рабол', 'нацио',
    'фунда', 'мятеж', 'анарх', 'монар', 'теокр', 'клери', 'реакц', 'прогр', 'мусул',
}

RATIO_KEYS = {
    'price', 'cover', 'popm_share', 'popm_target', 'radical', 'loyalist', 'sol', 'legit', 'literacy', 'cb',
    'trust', 'marg', 'panic', 'grate', 'r_game', 'r_yield', 'r_load', 'gload', 'base_rate', 'ib_rate',
    'rate_src', 'std', 'infl', 'mv0', 'target1', 'strength', 'gpm', 'crisis',
}

ALL_KEYS = (
    'gdp', 'm2', 'price', 'cover', 'cb', 'pool', 'pool_gross', 'pool_net', 'pool_constr',
    'treasury', 'debt', 'credit', 'bonds_abroad', 'inc', 'exp', 'savings', 'deposits', 'loans', 'bkcap',
    'popm', 'popm_share', 'popm_target', 'popm_cb', 'popm_bank', 'bankm', 'cbm', 'trm',
    'radical', 'loyalist', 'trust', 'marg', 'panic', 'cash_want', 'sol', 'literacy', 'legit',
    'govlv', 'privlv', 'comp_dep', 'grate', 'r_game', 'r_yield', 'r_load', 'gload', 'rlimit',
    'leak_cum', 'gap_cum', 'base_rate', 'ib_rate', 'rate_src', 'std', 'liab_conv', 'res_conv',
)

ACC_KEYS = (
    'm0', 'm1', 'm2', 'm3', 'cash', 'bcash', 'bkcash', 'cbdebt', 'bkbonds', 'trbonds',
    'abroad', 'fassets', 'fxmoney', 'fxliab', 'infl', 'surplus', 'other',
)

OPS = [
    ('o.countries', 'страны с моделью'),
    ('o.claims', 'записи требований'),
    ('o.banks', 'субъекты-банки'),
    ('o.orders', 'заявки бирж'),
    ('o.deals', 'сделки бирж'),
    ('o.assets', 'активы в стаканах'),
    ('o.clearing', 'страны в клиринге'),
    ('o.markets', 'рынки'),
    ('o.lines', 'строк лога'),
]

RATE_SRC_LABELS = {
    0: 'Не задан',
    1: 'Свободные банки (межбанк)',
    2: 'Частный ЦБ',
    3: 'Внешний ЦБ',
    4: 'Государственный ЦБ',
    5: 'Глава валютного союза',
}

STD_LABELS = {
    0: 'Нет стандарта',
    1: 'Золотой',
    2: 'Серебряный',
    3: 'Биметаллический',
    4: 'Золотодевизный',
    5: 'Фиат',
    6: 'Внешний девизный',
    7: 'Серебряно-девизный',
    8: 'Биметаллический девизный',
}

PROFILE_DESC = {
    'ld_scheduler_on_actions': ('Форк', 'Планировщик форка: главный цикл ежедневных/недельных/месячных шагов'),
    'ld_scheduler': ('Форк', 'Планировщик форка: распределение слотов и запуск шагов стран'),
    'ld_roles_on_actions': ('Форк', 'Месячный пересчёт ролей стран (А / Б / В)'),
    'ld_money_model_values': ('Форк', 'Формулы денежной модели (M0–M3, ставки, лимиты, покрытия)'),
    'ld_money_model': ('Форк', 'Недельный и месячный шаг денежной модели и счетов'),
    'ld_monetary_union_triggers': ('Форк', 'Проверки членства, главы и правил валютных союзов'),
    'ld_monetary_union': ('Форк', 'Логика валютных союзов (вход, выход, синхронизация паритета)'),
    'ld_claims': ('Форк', 'Реестр требований (долги, валютные резервы, перекрёстные права)'),
    'ld_bank_subjects': ('Форк', 'Субъекты-банки (книги банков, кредиты, дивиденды, филиалы)'),
    'ld_exchange_trade_values': ('Форк', 'Формулы бирж: оценка заявок, цен, ликвидности и спредов'),
    'ld_exchange_trade': ('Форк', 'Торговый цикл бирж: сведение стаканов, сделки, комиссии'),
    'ld_company_deposit_values': ('Форк', 'Расчёт долей и вкладов компаний в пуле'),
    'ld_company_accounts': ('Форк', 'Счета, кредиты и дистресс компаний'),
    'ld_ledger_values': ('Форк', 'Формулы реестра счетов и сверки двойной записи'),
    'ld_ledger': ('Форк', 'Проводки и сверка по запасам'),
    'ld_metal_accounts': ('Форк', 'Счета золота и серебра (ЦБ, банки, кубышка населения, казна)'),
    'ld_clearing': ('Форк', 'Международный клиринг, пересылка металла и расчёты'),
    'ld_diplomacy': ('Форк', 'Дипломатические последствия дефолтов и внешних долгов'),
    'ld_policy': ('Форк', 'Денежная и валютная политика (ИИ и игрок)'),
    'ld_war_monetary': ('Форк', 'Военная заморозка активов и монетарные шоки войны'),
    'ld_fund_books': ('Форк', 'Инвестиционные фонды: книги spread и value, арбитраж'),
    'ld_investment_fund': ('Форк', 'Паи, капитал и переоценка инвестиционных фондов'),
    'ld_acc_log': ('Форк', 'Вывод телеметрии и логов прогона (zz_ef_logs_on)'),
    'ld_run_log_values': ('Форк', 'Расчёт метрик для логов прогона'),
    'ld_trust': ('Форк', 'Доверие к деньгам и триггеры паники'),
    'ld_holder_losses': ('Форк', 'Перенос финансовых потерь в add_pop_wealth по 3 стратам'),
    'ld_roles_triggers': ('Форк', 'Проверки ролей стран А / Б / В (триггеры)'),
    'ld_fc_triggers': ('Форк', 'Триггеры финансовых центров и категорий стран'),
    '00_ef_on_action': ('Форк', 'E&F on_actions: месячный и резервный пульс стран'),
    'PSC_on_actions': ('PSC', 'Мод частного строительства (PSC): периодические обработчики'),
    'zz_PSC_construction': ('PSC', 'Мод частного строительства (PSC): расчёт стройки'),
    '00_default_strategy': ('Ваниль', 'ИИ-стратегия ванили (выбор целей, бюджета и развития)'),
    '00_diplomacy_values': ('Ваниль', 'Дипломатические расчёты ИИ ванили'),
    '01_power_bloc_values': ('Ваниль', 'Расчёты блоков держав ванили'),
    'movement_values': ('Ваниль', 'Расчёт поддержки и радикализма политических движений ванили'),
    '00_ideological_movements': ('Ваниль', 'Идеологические движения ванили'),
    '01_religious_movements': ('Ваниль', 'Религиозные движения ванили'),
    '02_cultural_movement': ('Ваниль', 'Культурные движения ванили'),
    '20_law_commitment': ('Ваниль', 'Обязательства ИИ по принятию законов (ваниль)'),
    '00_ai_regional_objectives': ('Ваниль', 'Региональные цели ИИ ванили'),
    'officers': ('Ваниль', 'Веса и доходы профессии «Офицеры» (ваниль)'),
    'academics': ('Ваниль', 'Веса и доходы профессии «Учёные» (ваниль)'),
    'aristocrats': ('Ваниль', 'Веса и доходы профессии «Аристократы» (ваниль)'),
    'bureaucrats': ('Ваниль', 'Веса и доходы профессии «Бюрократы» (ваниль)'),
    'clergymen': ('Ваниль', 'Веса и доходы профессии «Священники» (ваниль)'),
    'capitalists': ('Ваниль', 'Веса и доходы профессии «Капиталисты» (ваниль)'),
    'engineers': ('Ваниль', 'Веса и доходы профессии «Инженеры» (ваниль)'),
}

PROFILE_ON_ACTION_DESC = {
    'ld_sched_money_open': ('Форк', 'Шаг страны [1/7]: открытие шага, касса зданий, торговля, резервы ЦБ и sweep металла'),
    'ld_sched_clearing': ('Форк', 'Шаг страны [2/7]: облигационный реестр (купоны) и внутренний госкредит банков'),
    'ld_sched_banks_funds': ('Форк', 'Шаг страны [3/7]: подписка на паи и недельный шаг инвестиционных фондов'),
    'ld_sched_exchange': ('Форк', 'Шаг страны [4/7]: биржа — расчёт заявок прошлой недели и книга текущей'),
    'ld_sched_money': ('Форк', 'Шаг страны [5/7]: ядро денежной модели, кредиты, вклады, переоценка и сверка'),
    'ld_sched_banks': ('Форк', 'Шаг страны [6/7]: субъекты-банки, их доли и балансовые книги'),
    'ld_sched_money_close': ('Форк', 'Шаг страны [7/7]: закрытие шага, логи EFW, прокатка окон и GUI-мост'),
    'ld_sched_clearing_settle': ('Форк', 'Мировое закрытие недели: клиринг и расчёт международных позиций'),
    'ld_sched_exchange_close': ('Форк', 'Мировое закрытие недели: закрытие и очистка стаканов бирж'),
    'ld_sched_world': ('Форк', 'Мировой месячный проход: валютные союзы, биржи, фонды и мировые логи'),
    'zz_ef_sched_day': ('Форк', 'Ежедневный диспетчер планировщика (слоты стран и закрытие недели)'),
    'zz_ef_sched_step': ('Форк', 'Недельный шаг страны (корень цепочки ld_sched_*)'),
    'zz_ef_sched_country_day': ('Форк', 'Дневная проверка расписания страны (роли А / Б / В)'),
    'zz_ef_monthly_unscheduled': ('Форк', 'Месячный резервный шаг для стран вне расписания'),
}


def day_num(s):
    m = DATE_RE.match(s)
    if not m or m.group(1) not in MON:
        return 0
    return int(m.group(3)) * 372 + MON[m.group(1)] * 31 + int(m.group(2))


def ym(s):
    m = DATE_RE.match(s)
    if not m or m.group(1) not in MON:
        return None
    return int(m.group(3)), MON[m.group(1)]


def parse_kv(parts):
    """Parse both legacy 'key value' and commit-95791243 'key=value' tokens."""
    nums = {}
    strs = {}
    for x in parts:
        x = x.strip()
        if not x:
            continue
        eq = x.find('=')
        sp = x.find(' ')
        if eq > 0 and (sp < 0 or eq < sp):
            k, v = x[:eq], x[eq + 1:]
        elif sp > 0:
            k, v = x[:sp], x[sp + 1:]
        else:
            continue
        k = k.strip()
        v = v.strip()
        strs[k] = v
        try:
            nums[k] = float(v)
        except ValueError:
            pass
    return nums, strs


def r4(v):
    if v is None:
        return None
    if v == 0:
        return 0
    if not math.isfinite(v):
        return None
    x = round(v, -int(math.floor(math.log10(abs(v)))) + 3)
    return int(x) if x == int(x) else x


def r3(v):
    if v is None:
        return None
    if v == 0:
        return 0
    if not math.isfinite(v):
        return None
    x = round(v, -int(math.floor(math.log10(abs(v)))) + 2)
    return int(x) if x == int(x) else x


def fmt(v):
    if v is None:
        return '—'
    a = abs(v)
    if a >= 1e9:
        s = f'{v / 1e9:.2f} млрд'
    elif a >= 1e6:
        s = f'{v / 1e6:.2f} млн'
    elif a >= 1e4:
        s = f'{v / 1e3:.0f} тыс.'
    elif a >= 100:
        s = f'{v:.0f}'
    elif a >= 1:
        s = f'{v:.2f}'
    elif a == 0:
        s = '0'
    else:
        s = f'{v:.3f}'
    return s.replace('.', ',')


def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def resolve_log_path(run_arg):
    """Return (run_dir, log_path) for either a directory or a direct log file."""
    if os.path.isfile(run_arg):
        return os.path.dirname(os.path.abspath(run_arg)), os.path.abspath(run_arg)
    run_dir = os.path.abspath(run_arg)
    candidates = [
        os.path.join(run_dir, 'eflog.txt'),
        os.path.join(run_dir, 'normalized', 'eflog.txt'),
        os.path.join(run_dir, 'debug.log'),
        os.path.join(run_dir, 'logs', 'debug.log'),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return run_dir, p
    globs = sorted(glob.glob(os.path.join(run_dir, 'debug*.log')))
    if globs:
        return run_dir, globs[0]
    raise FileNotFoundError(f'Не найден eflog.txt или debug.log в {run_arg}')


def find_profile_csv(run_dir, explicit=None):
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    candidates = [
        os.path.join(run_dir, 'profile.csv'),
        os.path.join(run_dir, 'profile_after', 'profile.csv'),
        os.path.join(run_dir, 'profile', 'profile.csv'),
        os.path.join(os.path.dirname(run_dir), 'profile.csv'),
        os.path.join(os.path.dirname(run_dir), 'profile_after', 'profile.csv'),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


PROFILE_LINE_DESC = {
    ('ld_scheduler_on_actions.txt', '24'): ('ld_sched_money_open', 'Форк', 'Шаг страны [1/7]: открытие шага, касса зданий, торговля, резервы ЦБ и sweep металла'),
    ('ld_scheduler_on_actions.txt', '25'): ('ld_sched_clearing', 'Форк', 'Шаг страны [2/7]: облигационный реестр (купоны) и внутренний госкредит банков'),
    ('ld_scheduler_on_actions.txt', '26'): ('ld_sched_banks_funds', 'Форк', 'Шаг страны [3/7]: подписка на паи и недельный шаг инвестиционных фондов'),
    ('ld_scheduler_on_actions.txt', '27'): ('ld_sched_exchange', 'Форк', 'Шаг страны [4/7]: биржа — расчёт заявок прошлой недели и книга текущей'),
    ('ld_scheduler_on_actions.txt', '28'): ('ld_sched_money', 'Форк', 'Шаг страны [5/7]: ядро денежной модели, кредиты, вклады, переоценка и сверка'),
    ('ld_scheduler_on_actions.txt', '29'): ('ld_sched_banks', 'Форк', 'Шаг страны [6/7]: субъекты-банки, их доли и балансовые книги'),
    ('ld_scheduler_on_actions.txt', '30'): ('ld_sched_money_close', 'Форк', 'Шаг страны [7/7]: закрытие шага, логи EFW, прокатка окон и GUI-мост'),
    ('ld_scheduler_on_actions.txt', '31'): ('zz_ef_sched_step', 'Форк', 'Недельный шаг страны (корень цепочки ld_sched_*)'),
    ('ld_scheduler_on_actions.txt', '37'): ('zz_ef_sched_day_step', 'Форк', 'Ежедневный диспетчер планировщика (вызов day_step)'),
    ('ld_scheduler_on_actions.txt', '38'): ('zz_ef_sched_day', 'Форк', 'Корень планировщика: ежедневный цикл всех стран и закрытие недели'),
    ('ld_scheduler.txt', '104'): ('zz_ef_sched_day_step', 'Форк', 'Обход стран А/Б в ежедневном цикле планировщика'),
    ('ld_scheduler.txt', '111'): ('zz_ef_sched_country_day', 'Форк', 'Дневной шаг страны (проверка слота недели и месяца)'),
    ('ld_scheduler.txt', '113'): ('zz_ef_world_week_close', 'Форк', 'Еженедельное мировое закрытие (день 6)'),
    ('ld_scheduler.txt', '128'): ('zz_ef_sched_country_day', 'Форк', 'Проверка назначения слота (has_variable = zz_ef_week_phase)'),
    ('ld_scheduler.txt', '131'): ('zz_ef_sched_monthly', 'Форк', 'Месячные шаги стран (денежная модель, банки, ставки ЦБ, капитализация)'),
    ('ld_scheduler.txt', '142'): ('zz_ef_sched_step', 'Форк', 'Запуск недельного шага страны (trigger_event zz_ef_sched_step)'),
    ('ld_scheduler.txt', '226'): ('ld_sched_world', 'Форк', 'Мировое закрытие недели: открытие мирового окна (EFG) и мировые агрегаты'),
    ('ld_scheduler.txt', '227'): ('ld_sched_clearing_settle', 'Форк', 'Мировое закрытие недели: клиринг и расчёт международных позиций'),
    ('ld_scheduler.txt', '230'): ('ld_sched_clearing_settle', 'Форк', 'Мировое закрытие недели: клиринг и расчёт международных позиций'),
    ('ld_scheduler.txt', '232'): ('ld_sched_exchange_close', 'Форк', 'Мировое закрытие недели: закрытие стаканов бирж и мировой лог'),
    ('ld_scheduler.txt', '236'): ('ld_sched_exchange_close', 'Форк', 'Мировое закрытие недели: закрытие стаканов бирж / наследники металла'),
}

SCHED_SUBSYSTEM_SPEC = [
    ('ld_sched_money_open', [('ld_scheduler_on_actions.txt', '24')],
     'Шаг страны [1/7]: открытие шага, касса зданий, торговля, резервы ЦБ и sweep металла'),
    ('ld_sched_clearing', [('ld_scheduler_on_actions.txt', '25')],
     'Шаг страны [2/7]: облигационный реестр (купоны) и внутренний госкредит банков'),
    ('ld_sched_banks_funds', [('ld_scheduler_on_actions.txt', '26')],
     'Шаг страны [3/7]: подписка на паи и недельный шаг инвестиционных фондов'),
    ('ld_sched_exchange', [('ld_scheduler_on_actions.txt', '27')],
     'Шаг страны [4/7]: биржа — расчёт заявок прошлой недели и книга текущей'),
    ('ld_sched_money', [('ld_scheduler_on_actions.txt', '28')],
     'Шаг страны [5/7]: ядро денежной модели, кредиты, вклады, переоценка и сверка'),
    ('ld_sched_banks', [('ld_scheduler_on_actions.txt', '29')],
     'Шаг страны [6/7]: субъекты-банки, их доли и балансовые книги'),
    ('ld_sched_money_close', [('ld_scheduler_on_actions.txt', '30')],
     'Шаг страны [7/7]: закрытие шага, логи EFW, прокатка окон и GUI-мост'),
    ('ld_sched_clearing_settle', [('ld_scheduler.txt', '227'), ('ld_scheduler.txt', '228'), ('ld_scheduler.txt', '230')],
     'Мировое закрытие недели: клиринг и расчёт международных позиций'),
    ('ld_sched_exchange_close', [('ld_scheduler.txt', '232'), ('ld_scheduler.txt', '235'), ('ld_scheduler.txt', '236'), ('ld_scheduler.txt', '237')],
     'Мировое закрытие недели: закрытие и очистка стаканов бирж'),
    ('ld_sched_world', [('ld_scheduler.txt', '226'), ('ld_scheduler.txt', '231')],
     'Мировое закрытие: мировое окно EFG, валютные союзы, биржи и фонды'),
]


def _resolve_scheduler_lines():
    """Dynamically resolve line numbers in ld_scheduler_on_actions.txt and ld_scheduler.txt."""
    line_desc = dict(PROFILE_LINE_DESC)
    sub_spec = [list(x) for x in SCHED_SUBSYSTEM_SPEC]
    meta = {
        'sched_day_lines': {'38'},
        'world_block_start': 280,
        'world_block_end': 300,
        'world_stmts': [],  # list of (sub_key_or_None, start_line, inner_lines)
    }
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    oa_path = os.path.join(repo_root, 'common', 'on_actions', 'ld_scheduler_on_actions.txt')
    sc_path = os.path.join(repo_root, 'common', 'scripted_effects', 'ld_scheduler.txt')

    sub_locs = {name: [] for name, _, _ in SCHED_SUBSYSTEM_SPEC}
    sub_descs = {name: desc for name, _, desc in SCHED_SUBSYSTEM_SPEC}

    if os.path.isfile(oa_path):
        try:
            with open(oa_path, encoding='utf-8-sig', errors='replace') as f:
                oa_lines = f.readlines()
            cur_block = None
            for idx, ln in enumerate(oa_lines, 1):
                s = ln.strip()
                if s.startswith('#'):
                    continue
                m_blk = re.match(r'^([a-zA-Z0-9_]+)\s*=\s*\{', ln)
                if m_blk:
                    cur_block = m_blk.group(1)
                m_oa = re.search(r'on_action\s*=\s*(ld_sched_[a-z0-9_]+)', s)
                if m_oa:
                    sub = m_oa.group(1)
                    if sub in sub_locs:
                        sub_locs[sub].append(('ld_scheduler_on_actions.txt', str(idx)))
                        line_desc[('ld_scheduler_on_actions.txt', str(idx))] = (sub, 'Форк', sub_descs[sub])
                if 'zz_ef_sched_day_step = yes' in s:
                    line_desc[('ld_scheduler_on_actions.txt', str(idx))] = (
                        'zz_ef_sched_day_step', 'Форк', 'Ежедневный диспетчер планировщика (вызов day_step)')
                if cur_block == 'zz_ef_sched_step' and s == '}':
                    line_desc[('ld_scheduler_on_actions.txt', str(idx))] = (
                        'zz_ef_sched_step', 'Форк', 'Недельный шаг страны (корень цепочки ld_sched_*)')
                if cur_block == 'zz_ef_sched_day' and s == '}':
                    meta['sched_day_lines'].add(str(idx))
                    line_desc[('ld_scheduler_on_actions.txt', str(idx))] = (
                        'zz_ef_sched_day', 'Форк', 'Корень планировщика: ежедневный цикл всех стран и закрытие недели')
        except OSError:
            pass

    if os.path.isfile(sc_path):
        try:
            with open(sc_path, encoding='utf-8-sig', errors='replace') as f:
                sc_lines = f.readlines()
            in_world = False
            depth = 0
            cur_stmt = None
            for idx, ln in enumerate(sc_lines, 1):
                s = ln.strip()
                if s.startswith('#') or not s:
                    continue
                if re.match(r'^zz_ef_world_week_close\s*=\s*\{', ln):
                    in_world = True
                    depth = 1
                    meta['world_block_start'] = idx
                    continue
                if 'zz_ef_sched_monthly = yes' in s:
                    line_desc[('ld_scheduler.txt', str(idx))] = (
                        'zz_ef_sched_monthly', 'Форк', 'Месячные шаги стран (денежная модель, банки, ставки ЦБ, капитализация)')
                if 'on_action = zz_ef_sched_step' in s:
                    line_desc[('ld_scheduler.txt', str(idx))] = (
                        'zz_ef_sched_step', 'Форк', 'Запуск недельного шага страны (trigger_event zz_ef_sched_step)')
                if not in_world:
                    continue
                if depth == 1 and s != '}':
                    cur_stmt = {'start': idx, 'lines': [idx], 'sub': None}
                    meta['world_stmts'].append(cur_stmt)
                elif depth > 1 and cur_stmt is not None:
                    cur_stmt['lines'].append(idx)
                if cur_stmt is not None:
                    if 'zz_ef_world_window_open' in s:
                        cur_stmt['sub'] = 'ld_sched_world'
                    elif 'ld_sched_clearing_settle' in s:
                        cur_stmt['sub'] = 'ld_sched_clearing_settle'
                    elif 'ld_sched_exchange_close' in s:
                        cur_stmt['sub'] = 'ld_sched_exchange_close'
                depth += s.count('{') - s.count('}')
                if depth <= 0:
                    meta['world_block_end'] = idx
                    in_world = False
                    cur_stmt = None
            for st in meta['world_stmts']:
                sub = st['sub']
                if sub and sub in sub_locs:
                    loc = ('ld_scheduler.txt', str(st['start']))
                    if loc not in sub_locs[sub]:
                        sub_locs[sub].append(loc)
                    line_desc[loc] = (sub, 'Форк', sub_descs[sub])
        except OSError:
            pass

    for item in sub_spec:
        name = item[0]
        if sub_locs.get(name):
            # Put dynamically resolved locations first, keep static fallbacks after
            merged = list(sub_locs[name])
            for loc in item[1]:
                if loc not in merged:
                    merged.append(loc)
            item[1] = merged
    return line_desc, [tuple(x) for x in sub_spec], meta


def describe_profile_file(filename, item_name='', line='', line_desc=None):
    ld_map = line_desc if line_desc is not None else PROFILE_LINE_DESC
    if filename and line and (filename, str(line)) in ld_map:
        sub_name, cat, desc = ld_map[(filename, str(line))]
        return cat, f'{sub_name} — {desc}'
    if item_name and item_name in PROFILE_ON_ACTION_DESC:
        return PROFILE_ON_ACTION_DESC[item_name]
    stem = os.path.splitext(os.path.basename(filename))[0]
    if stem in PROFILE_DESC:
        return PROFILE_DESC[stem]
    for k, v in PROFILE_DESC.items():
        if stem.startswith(k):
            return v
    if stem.startswith('ld_') or stem.startswith('zz_ef'):
        return ('Форк', f'Скрипт форка ({filename})')
    if 'PSC' in stem or 'psc' in stem:
        return ('PSC', f'Мод частного строительства ({filename})')
    if stem.startswith('ycom_') or stem.startswith('00_') or stem.startswith('01_') or stem.startswith('02_') or stem.startswith('03_'):
        return ('Ваниль', f'Ванильный скрипт ({filename})')
    return ('Ваниль', f'Ванильный скрипт ({filename})') if filename else ('Ваниль/движок', 'Встроенный триггер/эффект движка')


def read_profile_csv(path):
    if not path or not os.path.isfile(path):
        return None
    dyn_line_desc, dyn_sub_spec, dyn_meta = _resolve_scheduler_lines()
    raw_rows = []
    meta = {'file': os.path.basename(path), 'path': path, 'capture_s': 0.0, 'ticks': 0}
    try:
        with open(path, encoding='utf-8', errors='replace', newline='') as f:
            rdr = csv.DictReader(f)
            for row in rdr:
                try:
                    cap_s = float(row.get('capture_s') or 0)
                    ticks = int(float(row.get('ticks') or 0))
                    if cap_s > meta['capture_s']:
                        meta['capture_s'] = cap_s
                    if ticks > meta['ticks']:
                        meta['ticks'] = ticks
                    incl_s = float(row.get('incl_s') or 0)
                    excl_s = float(row.get('excl_s') or 0)
                    raw_incl_ms = (row.get('incl_ms_per_tick') or '').strip()
                    raw_excl_ms = (row.get('excl_ms_per_tick') or '').strip()
                    incl_ms = float(raw_incl_ms) if raw_incl_ms else ((incl_s * 1000.0 / ticks) if ticks > 0 else 0.0)
                    excl_ms = float(raw_excl_ms) if raw_excl_ms else ((excl_s * 1000.0 / ticks) if ticks > 0 else 0.0)
                    if incl_ms == 0.0 and incl_s > 0.0 and ticks > 0:
                        incl_ms = incl_s * 1000.0 / ticks
                    if excl_ms == 0.0 and excl_s > 0.0 and ticks > 0:
                        excl_ms = excl_s * 1000.0 / ticks
                    calls = int(float(row.get('calls') or 0))
                except ValueError:
                    continue
                fname = (row.get('file') or '').strip()
                line = (row.get('line') or '').strip()
                section = (row.get('section') or '').strip()
                item_name = (row.get('name') or '').strip()
                shot = (row.get('shot') or '').strip()
                cat, desc = describe_profile_file(fname, item_name, line, dyn_line_desc)
                raw_rows.append({
                    'shot': shot,
                    'section': section,
                    'kind': (row.get('kind') or '').strip(),
                    'name': item_name,
                    'file': fname,
                    'line': line,
                    'incl_s': round(incl_s, 3),
                    'excl_s': round(excl_s, 3),
                    'calls': calls,
                    'incl_ms': round(incl_ms, 4),
                    'excl_ms': round(excl_ms, 4),
                    'cat': cat,
                    'desc': desc,
                })
    except OSError:
        return None

    if not raw_rows:
        return None

    # Deduplicate callees and callers by (file, line, name) keeping max incl_ms/excl_ms
    callees_map = {}
    callers_map = {}
    root_callees = []
    has_root_shot = any(r['shot'].lower() in ('e_root.png', 'root.png') and r['section'] == 'callees' for r in raw_rows)
    for r in raw_rows:
        key = (r['file'], r['line'], r['name'])
        if r['section'] == 'callees':
            if has_root_shot and r['shot'].lower() in ('e_root.png', 'root.png'):
                root_callees.append(dict(r))
            prev = callees_map.get(key)
            if prev is None or r['incl_ms'] > prev['incl_ms']:
                callees_map[key] = dict(r)
        else:
            prev = callers_map.get(key)
            if prev is None or r['excl_ms'] > prev['excl_ms']:
                callers_map[key] = dict(r)

    callees = sorted(callees_map.values(), key=lambda r: -r['incl_ms'])
    callers = sorted(callers_map.values(), key=lambda r: -r['excl_ms'])
    root_base = sorted(root_callees, key=lambda r: -r['incl_ms']) if root_callees else callees

    # Clean totals based on root shot (avoids double-counting child drill-down shots)
    total_root_ms = sum(r['incl_ms'] for r in root_base) or 1.0
    fork_root_ms = sum(r['incl_ms'] for r in root_base if r['cat'] == 'Форк')
    psc_root_ms = sum(r['incl_ms'] for r in root_base if r['cat'] == 'PSC')
    vanilla_root_ms = sum(r['incl_ms'] for r in root_base if r['cat'] not in ('Форк', 'PSC'))
    total_excl_ms = sum(r['excl_ms'] for r in callers) or 1.0

    # Find scheduler root (zz_ef_sched_day) for subsystem % denominator
    sched_root_ms = 0.0
    for r in callees:
        if (r['file'] == 'ld_scheduler_on_actions.txt' and r['line'] in dyn_meta['sched_day_lines']) or r['name'] == 'zz_ef_sched_day':
            sched_root_ms = max(sched_root_ms, r['incl_ms'])
    if sched_root_ms <= 0:
        sched_root_ms = fork_root_ms or total_root_ms

    for r in callees:
        r['pct'] = round(100.0 * r['incl_ms'] / total_root_ms, 1)
    for r in callers:
        r['pct'] = round(100.0 * r['excl_ms'] / total_excl_ms, 1)

    # Fallback mapping for zz_ef_world_week_close callees when profile.csv comes from a commit with shifted line numbers
    world_close_by_sub = {}
    w_stmts = dyn_meta.get('world_stmts') or []
    w_lo = dyn_meta.get('world_block_start', 280) - 80
    w_hi = dyn_meta.get('world_block_end', 300) + 80
    w_cands = {}
    for r in raw_rows:
        if r['section'] != 'callees' or r['file'] != 'ld_scheduler.txt' or not r['line'].isdigit():
            continue
        ln_i = int(r['line'])
        shot_l = r['shot'].lower()
        in_world_shot = ('world3' in shot_l or 'world2' in shot_l)
        if in_world_shot or (w_lo <= ln_i <= w_hi and r['calls'] > 0 and r['calls'] <= max(200, meta['ticks'])):
            prev = w_cands.get(ln_i)
            if prev is None or r['incl_ms'] > prev['incl_ms']:
                w_cands[ln_i] = r
    w_sorted = [w_cands[k] for k in sorted(w_cands)]
    if w_sorted and w_stmts:
        if len(w_sorted) == len(w_stmts):
            for st, row in zip(w_stmts, w_sorted):
                if st['sub']:
                    world_close_by_sub[st['sub']] = row
        else:
            shift = int(w_sorted[0]['line']) - w_stmts[0]['start']
            used_lines = set()
            for st in w_stmts:
                if not st['sub']:
                    continue
                target_ln = st['start'] + shift
                best_r = None
                best_d = 999
                for row in w_sorted:
                    rl = int(row['line'])
                    if rl in used_lines:
                        continue
                    dist = abs(rl - target_ln)
                    if dist <= 5 and dist < best_d:
                        best_d = dist
                        best_r = row
                if best_r is not None:
                    used_lines.add(int(best_r['line']))
                    world_close_by_sub[st['sub']] = best_r

    # 10 root scheduler subsystems (ld_sched_*)
    sched_subsystems = []
    for sub_name, loc_list, sub_desc in dyn_sub_spec:
        matched = None
        # Prefer exact positional mapping for zz_ef_world_week_close when all world-close statements are present
        if sub_name in world_close_by_sub:
            matched = world_close_by_sub[sub_name]
        else:
            for r in raw_rows:
                if r['section'] != 'callees':
                    continue
                if r['name'] == sub_name or (r['file'], r['line']) in loc_list:
                    if matched is None or r['incl_ms'] > matched['incl_ms']:
                        matched = r
        if matched is not None and sub_name in world_close_by_sub:
            for arr in (callees, callers):
                for item in arr:
                    if item['file'] == matched['file'] and item['line'] == matched['line']:
                        item['desc'] = f'{sub_name} — {sub_desc}'
        incl_v = matched['incl_ms'] if matched else 0.0
        excl_v = matched['excl_ms'] if matched else 0.0
        calls_v = matched['calls'] if matched else 0
        loc_str = f"{matched['file']}:{matched['line']}" if (matched and matched['file']) else (f"{loc_list[0][0]}:{loc_list[0][1]}" if loc_list else sub_name)
        sched_subsystems.append({
            'sub': sub_name,
            'file': matched['file'] if matched else (loc_list[0][0] if loc_list else ''),
            'line': matched['line'] if matched else (loc_list[0][1] if loc_list else ''),
            'loc': loc_str,
            'desc': sub_desc,
            'cat': 'Форк',
            'incl_ms': round(incl_v, 4),
            'excl_ms': round(excl_v, 4),
            'calls': calls_v,
            'pct_sched': round(100.0 * incl_v / sched_root_ms, 1) if sched_root_ms > 0 else 0.0,
            'pct_root': round(100.0 * incl_v / total_root_ms, 1) if total_root_ms > 0 else 0.0,
        })
    sched_subsystems.sort(key=lambda r: -r['incl_ms'])

    # Top-15 hottest fork lines: exclusive hotspots first, topped up by leaf/non-root fork callees
    fork_hot = []
    seen_fk = set()
    for r in callers:
        if r['cat'] == 'Форк' and r['excl_ms'] > 0:
            k = (r['file'], r['line'])
            if k not in seen_fk:
                seen_fk.add(k)
                item = dict(r)
                item['metric'] = 'excl'
                fork_hot.append(item)
    for r in callees:
        if len(fork_hot) >= 15:
            break
        if r['cat'] == 'Форк' and r['incl_ms'] > 0:
            k = (r['file'], r['line'])
            if k not in seen_fk:
                seen_fk.add(k)
                item = dict(r)
                item['metric'] = 'incl'
                fork_hot.append(item)
    fork_hot = fork_hot[:15]

    # Top-5 vanilla (exclusive hotspots + top-5 root inclusive) for comparison
    vanilla_top5_excl = [dict(r) for r in callers if r['cat'] not in ('Форк', 'PSC') and r['excl_ms'] > 0][:5]
    vanilla_top5_incl = []
    for r in root_base:
        if r['cat'] not in ('Форк', 'PSC') and r['incl_ms'] > 0:
            item = dict(r)
            item['pct'] = round(100.0 * r['incl_ms'] / total_root_ms, 1)
            vanilla_top5_incl.append(item)
            if len(vanilla_top5_incl) >= 5:
                break

    # Aggregate by file (deduplicated)
    by_file = defaultdict(lambda: {'incl_ms': 0.0, 'excl_ms': 0.0, 'calls': 0, 'items': 0})
    for r in root_base:
        if r['file']:
            bf = by_file[r['file']]
            bf['incl_ms'] += r['incl_ms']
            bf['calls'] += r['calls']
            bf['items'] += 1
    for r in callers:
        if r['file']:
            bf = by_file[r['file']]
            bf['excl_ms'] += r['excl_ms']
            if bf['items'] == 0:
                bf['calls'] += r['calls']
            bf['items'] += 1
    file_rows = []
    for fname, bf in by_file.items():
        cat, desc = describe_profile_file(fname)
        file_rows.append({
            'file': fname,
            'cat': cat,
            'desc': desc,
            'incl_ms': round(bf['incl_ms'], 4),
            'excl_ms': round(bf['excl_ms'], 4),
            'calls': bf['calls'],
            'pct_incl': round(100.0 * bf['incl_ms'] / total_root_ms, 1),
            'pct_excl': round(100.0 * bf['excl_ms'] / total_excl_ms, 1),
        })
    file_rows.sort(key=lambda r: -(r['incl_ms'] + r['excl_ms']))

    meta['total_incl_ms'] = round(total_root_ms, 2)
    meta['total_excl_ms'] = round(total_excl_ms, 2)
    meta['sched_root_ms'] = round(sched_root_ms, 2)
    meta['fork_root_ms'] = round(fork_root_ms, 2)
    meta['vanilla_root_ms'] = round(vanilla_root_ms, 2)
    meta['psc_root_ms'] = round(psc_root_ms, 2)
    meta['fork_pct'] = round(100.0 * fork_root_ms / total_root_ms, 1)
    return {
        'meta': meta,
        'sched_subsystems': sched_subsystems,
        'fork_hotspots': fork_hot,
        'vanilla_top5_incl': vanilla_top5_incl,
        'vanilla_top5_excl': vanilla_top5_excl,
        'callees': callees[:30],
        'callers': callers[:30],
        'by_file': file_rows[:25],
    }


def read_errors(run_dir):
    search_dirs = [run_dir]
    parent = os.path.dirname(run_dir)
    if os.path.basename(run_dir) == 'normalized' and os.path.isdir(parent):
        search_dirs.append(parent)
    files = []
    for d in search_dirs:
        files += sorted(glob.glob(os.path.join(d, 'errparts', '*')))
        files += sorted(glob.glob(os.path.join(d, 'error*.log')))
        files += sorted(glob.glob(os.path.join(d, 'game*.log')))
    cnt = defaultdict(int)
    seen = set()
    for p in files:
        if not os.path.isfile(p):
            continue
        try:
            txt = open(p, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        for blk in txt.split('\n['):
            m = re.search(r'Script location: (common/[^\s:]+):(\d+)', blk)
            if not m:
                continue
            key = blk[:400]
            if key in seen:
                continue
            seen.add(key)
            cnt[m.group(1)] += 1
    return sorted(cnt.items(), key=lambda kv: -kv[1])


def read_run(run_arg, until, profile_arg=None):
    run_dir, log_path = resolve_log_path(run_arg)
    lim = (int(until), round((until - int(until)) * 100) or 12)

    last = defaultdict(dict)
    avg = defaultdict(lambda: defaultdict(list))
    summ = defaultdict(lambda: defaultdict(float))
    cty = defaultdict(lambda: defaultdict(dict))
    cavg = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))

    # New subject-level stores
    # bank_book: country -> month -> kind -> aggregated dict
    bk_mo = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(float))))
    bk_cnt = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    bk_last_books = defaultdict(list)  # country -> last month's books summary
    bk_last_mo = {}

    # branches: EFK|branch_month (preferred) or EFK|branch (fallback)
    br_mo_m = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    br_mo_f = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    br_rows_m = defaultdict(list)
    br_rows_f = defaultdict(list)
    br_last_mo_m = None
    br_last_mo_f = None

    # funds: EFU
    fd_mo = defaultdict(lambda: defaultdict(dict))  # country -> key -> {mo: val}
    fd_last = {}
    fd_by_date = defaultdict(dict)
    allc_by_date = defaultdict(dict)

    # companies: EFJ|comp and EFJ|comp_sum
    co_sum_mo = defaultdict(lambda: defaultdict(dict))
    co_last_by_cty = defaultdict(dict)  # country -> comp_name -> dict
    co_distress_mo = defaultdict(lambda: defaultdict(int))  # country -> mo -> count

    # exchanges: EFD|xch_month
    xch = defaultdict(lambda: defaultdict(dict))
    xlast = {}
    xtot = defaultdict(float)

    # EFF gross monthly flows (new commit 95791243): tag -> asset -> dir_key -> mo -> {'v': val, 'm': money}
    eff_tag = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))))
    eff_world = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0.0, 0.0])))
    has_eff_new = False

    # Feedback & holder losses: [u, m, l, bank_loss, p (peasants 4th class)]
    hl_mo = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0.0]))
    hl_world = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0.0])

    # Monetary unions & clearing
    mu_state = {}  # country -> last mu dict
    mu_events = []  # (date, mo, country, kind, detail)
    efx_mo = defaultdict(lambda: defaultdict(dict))  # country -> key -> {mo: val}
    efn_mo = defaultdict(dict)  # key -> {mo: val}

    # Crisis timeline events: list of (day, date, mo, country, kind, severity, detail)
    crises = []
    prev_panic = {}
    prev_crisis = {}

    # Diagnostics & checks
    allc = defaultdict(dict)
    first_seen, last_seen, gdp0 = {}, {}, {}
    tags = {}  # country -> tag
    tag_to_name = {}
    mkt_of = {}
    mkt_gap = defaultdict(float)
    mkt_grp = defaultdict(lambda: defaultdict(float))
    lk_first, lk_last = {}, {}
    gap_wk = {}
    gap_cty = defaultdict(float)
    cwk = []
    fills = defaultdict(lambda: defaultdict(list))
    bsub = defaultdict(float)
    leak = {}
    rest_cty = {}
    rest_week = defaultdict(list)
    week_top = defaultdict(list)
    world_week = []

    chk = dict(
        lines=0, efq=0, diff=0.0, mdiff=0.0, mdiff_at='',
        bank_sum_n=0, bank_sum_bad=0,
        branch_n=0, branch_bad=0, branch_diff=0.0,
        mrest_g=0.0, mrest_s=0.0,
        fails=[], last='',
    )
    other = other_tr = 0.0
    mo0 = None
    items = {}
    raw_speed_pts = []  # (ordinal, wall_sec) from raw debug.log if present
    wall_day_offset = 0
    prev_wall_sec = None

    with open(log_path, encoding='utf-8', errors='replace') as fh:
        for raw_ln in fh:
            if len(raw_ln) >= 6 and raw_ln[0] == 'E' and raw_ln[1] == 'F' and raw_ln[3] == '|':
                ln = raw_ln.rstrip('\r\n')
                tm = None
            elif 'EF' in raw_ln:
                m_ef = EF_RE.search(raw_ln)
                if not m_ef:
                    continue
                ln = m_ef.group(1).rstrip('\r\n')
                tm = TIME_RE.search(raw_ln)
            else:
                continue

            p = ln.split('|')
            if len(p) < 4:
                continue
            mo = ym(p[1])
            if mo is None or mo > lim:
                continue
            chk['lines'] += 1
            chk['last'] = p[1]
            if chk['lines'] == 1:
                mo0 = mo

            if tm and chk['lines'] % 25 == 0:
                ws = int(tm.group(1)) * 3600 + int(tm.group(2)) * 60 + int(tm.group(3))
                if prev_wall_sec is not None and ws < prev_wall_sec - 3600:
                    wall_day_offset += 86400
                prev_wall_sec = ws
                m_dt = DATE_RE.match(p[1])
                if m_dt:
                    try:
                        from datetime import date as _date
                        raw_speed_pts.append((_date(int(m_dt.group(3)), MON[m_dt.group(1)], int(m_dt.group(2))).toordinal(), ws + wall_day_offset))
                    except ValueError:
                        pass

            pre, dt_str, who, k3 = p[0], p[1], p[2], p[3]
            summ['o.lines'][mo] += 1

            # --- New EFF gross monthly flows ---
            if pre == 'EFF' and len(p) >= 7 and p[6].startswith('val='):
                has_eff_new = True
                tag, asset, fr, to = who, k3, p[4], p[5]
                nums, _ = parse_kv(p[6:])
                val = nums.get('val', 0.0)
                money = nums.get('money', 0.0)
                dkey = f'{fr}->{to}'
                rec = eff_tag[tag][asset][dkey][mo]
                rec[0] += val
                rec[1] += money
                wrec = eff_world[asset][dkey][mo]
                wrec[0] += val
                wrec[1] += money
                continue

            # --- World object counters ---
            if pre == 'EFI' and who == 'WORLD':
                d, _ = parse_kv(p[3:])
                last['o.claims'][mo] = d.get('n_m', 0) + d.get('n_b', 0) + d.get('n_f', 0) + d.get('n_s', 0)
            elif pre == 'EFG' and who == 'WORLD':
                d, _ = parse_kv(p[3:])
                avg['o.clearing'][mo].append(d.get('n', 0))
                for k in ('in', 'out', 'hume', 'hume_abs', 'wexp', 'wimp'):
                    if k in d:
                        avg['g.' + k][mo].append(d[k])
            elif pre == 'EFN' and who == 'WORLD':
                d, _ = parse_kv(p[3:])
                for k in ('n', 'groups', 'grp', 'x', 'fee', 'unpaid', 'unrec', 'metal', 'debt', 'rp', 'rm'):
                    if k in d:
                        efn_mo[k][mo] = d[k]
            elif pre == 'EFD' and who == 'WORLD':
                d, _ = parse_kv(p[3:])
                for k in ('orders', 'deals', 'assets', 'arb_g', 'fund_buy_g', 'fund_sell_g', 'fx_g', 'metal_g'):
                    if k in d:
                        last['o.' + k][mo] = d[k]
            elif pre == 'EFJ' and k3 == 'bank_subj':
                d, _ = parse_kv(p[4:])
                bsub[dt_str] += d.get('n', 0)
            elif pre == 'EFU':
                summ['o.funds_l'][mo] += 1
                d, _ = parse_kv(p[3:])
                if 'dep' in d:
                    for k in ('dep', 'capital', 'shares', 'in_abroad', 'interest', 'room', 'xch_fee', 'xch_tr',
                              'assets', 'debt', 'units', 'equity', 'pnl', 'inc', 'exp', 'arb'):
                        if k in d:
                            fd_mo[who][k][mo] = d[k]
                            summ['fd.' + k][mo] += d[k]
                    fd_rec = dict(d, _date=dt_str)
                    fd_last[who] = fd_rec
                    fd_by_date[dt_str][who] = fd_rec
            elif pre == 'EFV' and k3 == 'mkt':
                summ['o.markets'][mo] += 1
                d, _ = parse_kv(p[4:])
                for m_ch in ('g', 's'):
                    if d.get('buyo_' + m_ch, 0) > 0:
                        fills[mo][m_ch].append((d.get('fill_' + m_ch, 1.0), d['buyo_' + m_ch]))
            elif pre == 'EFW' and k3 == 'all':
                summ['o.countries'][mo] += 1
                d, st = parse_kv(p[4:])
                allc_rec = dict(d, _date=dt_str)
                allc[who] = allc_rec
                allc_by_date[dt_str][who] = allc_rec
                tg = st.get('tag')
                if tg:
                    tags[who] = tg
                    if tg not in tag_to_name:
                        tag_to_name[tg] = who
                if 'leak_cum' in d:
                    mk = st.get('mkt', '?')
                    rec = (mk, d['leak_cum'], d.get('gap_cum'))
                    if who not in lk_first and mo != mo0:
                        lk_first[who] = rec
                    if who in lk_first:
                        lk_last[who] = rec
                if who not in first_seen:
                    first_seen[who] = mo
                    gdp0[who] = d.get('gdp', 0.0)
                last_seen[who] = mo
                for k in ALL_KEYS:
                    if k in d:
                        cty[who][k][mo] = d[k]
                for k in ('pool', 'm2', 'gdp', 'debt', 'credit', 'popm', 'savings', 'treasury', 'bkcap', 'loans',
                          'deposits', 'popm_cb', 'popm_bank', 'bonds_abroad', 'cbm', 'trm', 'bankm',
                          'comp_dep', 'liab_conv', 'res_conv', 'inc', 'exp'):
                    if k in d:
                        summ['a.' + k][mo] += d[k]
                if 'popm_target' in d and 'savings' in d:
                    summ['a.target_money'][mo] += d['popm_target'] * (d['savings'] + d.get('popm', 0))
                # Track panic onset for crisis timeline
                pv = int(d.get('panic', 0))
                if pv > 0 and prev_panic.get(who, 0) == 0:
                    crises.append((day_num(dt_str), dt_str, mo, who, 'panic', 'warn',
                                   f'Доверие {d.get("trust", 0):.2f}, радикалы {100 * d.get("radical", 0):.1f}%', None))
                prev_panic[who] = pv
            elif pre == 'EFW' and len(p) > 4 and k3 == 'acc':
                d, _ = parse_kv(p[4:])
                if who == 'WORLD':
                    for k, v in d.items():
                        last['w.' + k][mo] = v
                else:
                    for k in ACC_KEYS:
                        if k in d:
                            cty[who][k][mo] = d[k]
            elif pre == 'EFW' and len(p) > 4 and k3 == 'budget':
                d, _ = parse_kv(p[4:])
                for k, v in d.items():
                    cavg[who][k][mo].append(v)
            elif pre == 'EFX':
                d, _ = parse_kv(p[3:])
                for k in ('std', 'mv0', 'target1', 'strength', 'gpm', 'crisis',
                          'clr_hume', 'clr_paid', 'clr_got', 'clr_debt', 'clr_unm', 'clr_metal', 'clr_cur_out', 'clr_fx_in', 'clr_back'):
                    if k in d:
                        efx_mo[who][k][mo] = d[k]
                crv = int(d.get('crisis', 0))
                if crv > 0 and prev_crisis.get(who, 0) == 0:
                    crises.append((day_num(dt_str), dt_str, mo, who, 'crisis_fx', 'bad',
                                   f'Остановка размена / валютный кризис (std={int(d.get("std", 0))}, cover={d.get("cover", 0):.2f})', None))
                prev_crisis[who] = crv
            elif pre == 'EFR' and 'leak ' in ln:
                d, _ = parse_kv(p[3:])
                v = d.get('leak', 0.0)
                summ['r.eng_gap'][mo] += v
                if mo != mo0:
                    gap_wk[(who, dt_str)] = v
                    gap_cty[who] += v
            elif pre == 'EFO':
                d, _ = parse_kv(p[3:])
                for k in REST_KEYS:
                    if k in d and d[k]:
                        v = d[k]
                        summ['r.' + k][mo] += v
                        if mo == mo0:
                            continue
                        rc = rest_cty.setdefault(k, defaultdict(float))
                        rc[who] += v
                        top = rest_week[k]
                        top.append((abs(v), dt_str, who, v))
                        if len(top) > 40:
                            top.sort(reverse=True)
                            del top[10:]
            elif pre == 'EFM':
                if k3 == 'modg':
                    pass
                elif k3 in ('mu', 'mu_join', 'mu_join_through', 'mu_leave', 'mu_sync', 'mu_head'):
                    d, st = parse_kv(p[4:])
                    if k3 == 'mu':
                        mu_state[who] = dict(d, code=st.get('code', ''), _date=dt_str)
                    else:
                        mu_events.append((day_num(dt_str), dt_str, mo, who, k3,
                                          f'союз #{int(d.get("union", 0))}' +
                                          (f', паритет {d.get("parity_old", 0):.3f}→{d.get("parity", 0):.3f}' if 'parity' in d else '')))
                elif k3 in ('std_switch', 'ai_parity', 'default_dip') or k3.startswith('je_') or 'fork40' in k3:
                    d, _ = parse_kv(p[4:])
                    if k3 == 'std_switch':
                        crises.append((day_num(dt_str), dt_str, mo, who, 'std_switch', 'warn',
                                       f'Смена стандарта: {STD_LABELS.get(int(d.get("old", 0)), "?")} → {STD_LABELS.get(int(d.get("new", d.get("std", 0))), "?")}', None))
                    elif k3 == 'ai_parity':
                        crises.append((day_num(dt_str), dt_str, mo, who, 'parity', 'warn',
                                       f'Девальвация/паритет: {d.get("parity_before", 0):.3f} → {d.get("parity", 0):.3f} (cover {d.get("cover", 0):.2f})', None))
                    elif k3 == 'default_dip':
                        crises.append((day_num(dt_str), dt_str, mo, who, 'default', 'bad',
                                       f'Дипломатический дефолт (облигации у держателей: {fmt(d.get("held", 0))})', None))
                    else:
                        crises.append((day_num(dt_str), dt_str, mo, who, 'je', 'warn',
                                       f'Дневник FORK-40 ({k3}): {" ".join(p[4:])[:120]}', None))
                else:
                    d, st = parse_kv(p[3:])
                    mk = st.get('mkt', '?')
                    mkt_of[(who, dt_str)] = mk
                    if 'bal' in d:
                        summ['r.mkt_gap'][mo] += d['bal']
                        mkt_gap[mk] += d['bal']
                        for g in ('fin', 'psc', 'metal'):
                            v = d.get('gap_' + g)
                            if v is not None:
                                summ['r.gap_' + g][mo] += v
                                mkt_grp[mk][g] += v
            elif pre == 'EFQ':
                chk['efq'] += 1
                d, _ = parse_kv(p[3:])
                summ['r.efq_g'][mo] += d.get('oth_g', 0)
                summ['r.efq_s'][mo] += d.get('oth_s', 0)
            elif pre == 'EFK' and k3 == 'bank_fail':
                chk['fails'].append(p[1:])
                d, _ = parse_kv(p[4:])
                cbl = d.get('cb_loss', 0.0)
                crises.append((day_num(dt_str), dt_str, mo, who, 'bank_fail', 'bad',
                               f'Банкротство банка: остаток после списания ЦБ {fmt(d.get("hole", 0))}, потери населения {fmt(d.get("pop_loss", 0))}',
                               round(cbl, 2)))
            elif pre == 'EFK' and k3 in ('branch', 'branch_month'):
                d, st = parse_kv(p[4:])
                if k3 == 'branch':
                    chk['branch_n'] += 1
                    bd = max(abs(d.get('host_diff', 0)), abs(d.get('home_diff', 0)))
                    if bd > chk['branch_diff']:
                        chk['branch_diff'] = bd
                    if bd > 0.01:
                        chk['branch_bad'] += 1
                if 'dep' in d or 'cap' in d or 'inc' in d:
                    is_m = (k3 == 'branch_month')
                    bm = (br_mo_m if is_m else br_mo_f)[who][mo]
                    bm['n'] += 1
                    for k in ('dep', 'cc', 'bc', 'cap', 'inc', 'exp'):
                        bm[k] += d.get(k, 0.0)
                    row_b = {
                        'host': who,
                        'parent': st.get('parent', '?'),
                        'parent_kind': st.get('parent_kind', ''),
                        'company': st.get('company', ''),
                        'dep': round(d.get('dep', 0), 1),
                        'cc': round(d.get('cc', 0), 1),
                        'bc': round(d.get('bc', 0), 1),
                        'cap': round(d.get('cap', 0), 1),
                        'inc': round(d.get('inc', 0), 2),
                        'exp': round(d.get('exp', 0), 2),
                    }
                    if is_m:
                        br_rows_m[mo].append(row_b)
                        if br_last_mo_m is None or mo > br_last_mo_m:
                            br_last_mo_m = mo
                    else:
                        br_rows_f[mo].append(row_b)
                        if br_last_mo_f is None or mo > br_last_mo_f:
                            br_last_mo_f = mo
            elif pre == 'EFJ' and k3 == 'bank_sum':
                d, _ = parse_kv(p[4:])
                chk['bank_sum_n'] += 1
                df = abs(d.get('diff', 0))
                mdf = abs(d.get('map_diff', 0))
                chk['diff'] = max(chk['diff'], df)
                if mdf > chk['mdiff']:
                    chk['mdiff'] = mdf
                    chk['mdiff_at'] = f'{dt_str}, {who}'
                if df > 0.01 or mdf > 0.01:
                    chk['bank_sum_bad'] += 1
                if 'free' in d:
                    cavg[who]['bk_free'][mo].append(d['free'])
                if 'over' in d:
                    cavg[who]['bk_over'][mo].append(d['over'])
                if 'cap_ratio' in d:
                    cavg[who]['bk_cap_ratio'][mo].append(d['cap_ratio'])
            elif pre == 'EFJ' and k3 == 'bank_book':
                d, st = parse_kv(p[4:])
                kind = st.get('kind', 'other')
                agg = bk_mo[who][mo][kind]
                bk_cnt[who][mo][kind] += 1
                lv = max(1.0, d.get('levels', 1.0))
                for k in ('levels', 'cap', 'dep', 'cc', 'bc', 'cbd', 'inv', 'mg', 'ms', 'cash', 'inc', 'free',
                          'bonds', 'inc_month', 'exp', 'woff'):
                    if k in d:
                        agg[k] += d[k]
                if 'rate' in d:
                    agg['_rate_w'] += d['rate'] * lv
                    agg['_lv_w'] += lv
                if 'lrate' in d:
                    agg['_lrate_w'] += d['lrate'] * lv
                if bk_last_mo.get(who) != mo:
                    bk_last_mo[who] = mo
                    bk_last_books[who] = []
                bk_last_books[who].append(dict(d, kind=kind))
            elif pre == 'EFJ' and k3 == 'comp':
                cname = p[4] if len(p) > 4 else '?'
                d, _ = parse_kv(p[5:])
                co_last_by_cty[who][cname] = dict(d, name=cname, _date=dt_str)
                if d.get('distress', 0) > 0:
                    co_distress_mo[who][mo] += 1
            elif pre == 'EFJ' and k3 == 'comp_sum':
                d, _ = parse_kv(p[4:])
                for k in ('bcash', 'comp_levels', 'comp_dep', 'acc_sum', 'bc_debt', 'co_debt', 'share'):
                    if k in d:
                        co_sum_mo[who][k][mo] = d[k]
            elif pre == 'EFJ' and k3 == 'hold_loss':
                d, _ = parse_kv(p[4:])
                u, m_v, l_v = d.get('u', 0), d.get('m', 0), d.get('l', 0)
                p_v = d.get('p', d.get('peasants', 0))
                hl = hl_mo[who][mo]
                hl[0] += u
                hl[1] += m_v
                hl[2] += l_v
                hl[4] += p_v
                hw = hl_world[mo]
                hw[0] += u
                hw[1] += m_v
                hw[2] += l_v
                hw[4] += p_v
            elif pre == 'EFJ' and k3 == 'bank_loss':
                d, _ = parse_kv(p[4:])
                loss = d.get('loss', 0)
                hl_mo[who][mo][3] += loss
                hl_world[mo][3] += loss
                crises.append((day_num(dt_str), dt_str, mo, who, 'bank_loss', 'bad',
                               f'Отказ спасать банк: потери {fmt(loss)} (m={int(d.get("m", 0))}, u={int(d.get("u", 0))}, доверие {d.get("trust", 0):.2f})', None))
            elif pre == 'EFZ':
                d, _ = parse_kv(p[3:])
                for k in ('pts', 'total', 'csec_lv'):
                    if k in d:
                        cavg[who]['psc_' + k][mo].append(d[k])
            elif pre == 'EFV' and who == 'WORLD':
                d, _ = parse_kv(p[3:])
                for k, v in d.items():
                    avg['m.' + k][mo].append(v)
                    if k in ('buy_g', 'sell_g', 'buy_s', 'sell_s'):
                        last['m.last_' + k][mo] = v
                chk['mrest_g'] = max(chk['mrest_g'], abs(d.get('rest_g', 0)))
                chk['mrest_s'] = max(chk['mrest_s'], abs(d.get('rest_s', 0)))
            elif pre == 'EFV' and k3 in ('rev_start', 'sec_start'):
                _, st = parse_kv(p[4:])
                crises.append((day_num(dt_str), dt_str, mo, who or st.get('target', '?'), 'rev', 'warn',
                               f'{"Революция" if k3 == "rev_start" else "Сецессия"}: {st.get("target", "")}', None))
            elif pre == 'EFJ' and k3 == 'lvl':
                d, _ = parse_kv(p[4:])
                summ['l.steps'][mo] += 1
                summ['l.pool'][mo] += d.get('pool', 0)
                summ['l.tr'][mo] += d.get('tr', 0)
                summ['l.d_govlv'][mo] += d.get('d_govlv', 0)
            elif pre == 'EFJ' and who == 'WORLD' and k3.startswith('other '):
                d, _ = parse_kv(p[3:])
                other += d.get('other', 0)
                other_tr += d.get('other_tr', 0)
                world_week.append((dt_str, d.get('other', 0), day_num(dt_str)))
                last['w.other'][mo] = other
                last['w.other_tr'][mo] = other_tr
            elif pre == 'EFJ' and k3.startswith('other '):
                d, _ = parse_kv(p[3:])
                lk = leak.setdefault(who, {'first': d.get('other', 0), 'first_at': dt_str, 'jump': 0, 'jump_at': ''})
                lk['last'] = d.get('other', 0)
                lk['last_at'] = dt_str
                for k in ('other_pool', 'other_tr', 'lvl_pool', 'lvl_tr', 'bk_woff', 'heir_debt', 'heir_tr'):
                    if k in d:
                        lk[k] = d[k]
                dw = d.get('d_other', 0)
                if abs(dw) > abs(lk['jump']):
                    lk['jump'], lk['jump_at'] = dw, dt_str
                if dw:
                    cwk.append((day_num(dt_str), who, dw))
                for k in ('lvl_pool', 'lvl_tr'):
                    if k in d:
                        items[(k, who)] = d[k]
                        last['l.' + k][mo] = sum(v for (kk, _), v in items.items() if kk == k)
            elif pre == 'EFD' and len(p) > 4 and k3 == 'xch_month':
                d, _ = parse_kv(p[4:])
                # Normalize FX turnover to to_fx_g only (avoid legacy to_m_g duplicate)
                if 'to_fx_g' not in d and 'to_m_g' in d:
                    d['to_fx_g'] = d['to_m_g']
                d.pop('to_m_g', None)
                for k in ('to_g', 'to_fx_g', 'to_b_g', 'to_s_g', 'to_e_g', 'to_f_g', 'heat', 'cap_g', 'cap_base_g', 'members',
                          'nav', 'foreign', 'deals', 'assets', 'fee_g', 'fund_arb', 'bid_vol', 'ask_vol', 'freeze'):
                    if k in d:
                        xch[who][k][mo] = d[k]
                xtot[who] += d.get('to_g', 0)
                xlast[who] = dict(d, _date=dt_str)
                if d.get('freeze', 0) > 0:
                    crises.append((day_num(dt_str), dt_str, mo, who, 'xch_freeze', 'warn',
                                   f'Заморозка биржи (freeze={int(d["freeze"])})', None))

    # Choose branch_month over branch fallback
    br_mo = br_mo_m if br_mo_m else br_mo_f
    br_rows_by_mo = br_rows_m if br_rows_m else br_rows_f
    br_last_mo = br_last_mo_m if br_rows_m else br_last_mo_f

    # World week top jumpers
    cwk.sort()
    i = 0
    prev_d = -1
    for dt_s, _, dd in sorted(world_week, key=lambda x: x[2]):
        while i < len(cwk) and cwk[i][0] <= dd:
            if cwk[i][0] > prev_d:
                week_top[dt_s].append((abs(cwk[i][2]), cwk[i][1], cwk[i][2]))
            i += 1
        week_top[dt_s] = sorted(week_top[dt_s], reverse=True)[:3]
        prev_d = dd

    # Market gap vs leak_cum
    mkt_line = defaultdict(float)
    for key, v in gap_wk.items():
        if key in mkt_of:
            mkt_line[mkt_of[key]] += v
    mkt_all, mkt_n, mkt_gcum = defaultdict(float), defaultdict(int), {}
    cty_d_leak = {}
    cty_d_gap = {}
    for c, (mk, lc, gc) in lk_last.items():
        f = lk_first[c]
        dl = lc - f[1]
        cty_d_leak[c] = dl
        mkt_all[mk] += dl
        mkt_n[mk] += 1
        if gc is not None:
            dg = gc - (f[2] or 0)
            cty_d_gap[c] = dg
            if tags.get(c) == mk:
                mkt_gcum[mk] = dg

    if mkt_gcum:
        mkt_rows = [(m, mkt_n[m], round(mkt_all[m]), round(g), {k: round(v) for k, v in mkt_grp[m].items()})
                    for m, g in sorted(mkt_gcum.items(), key=lambda kv: kv[1])[:20]]
        mkt_world = (round(sum(mkt_all.values())), round(sum(mkt_gcum.values())))
    else:
        mkt_rows = [(m, 0, round(mkt_line.get(m, 0)), round(g), {k: round(v) for k, v in mkt_grp[m].items()})
                    for m, g in sorted(mkt_gap.items(), key=lambda kv: kv[1])[:15]]
        mkt_world = (round(sum(cty_d_leak.values())), round(sum(mkt_gap.values()))) if cty_d_leak else None

    for dt_s, n in bsub.items():
        m_dt = ym(dt_s)
        if m_dt:
            avg['o.banks'][m_dt].append(n)

    months = sorted(
        {m for s in last.values() for m in s}
        | {m for s in avg.values() for m in s}
        | {m for s in summ.values() for m in s}
        | {m for cc in cty.values() for dm in cc.values() for m in dm}
    )
    idx = {m: j for j, m in enumerate(months)}

    def ser(dm, nd=None):
        v = [None] * len(months)
        for m, x in dm.items():
            if m in idx:
                v[idx[m]] = round(x, nd) if nd is not None else r4(x)
        return v

    S = {'t': [round(y + (m - 1) / 12, 3) for y, m in months]}
    for k, dm in last.items():
        S[k] = ser(dm)
    for k, dm in avg.items():
        S[k] = ser({m: sum(x) / len(x) for m, x in dm.items()})
    for k, dm in summ.items():
        S[k] = ser(dm)
    for k, dm in efn_mo.items():
        S['n.' + k] = ser(dm)
    for ci, cname in enumerate(('u', 'm', 'l', 'bank', 'p')):
        S['hl.' + cname] = ser({m: v[ci] for m, v in hl_world.items()})

    for metal, u in (('g', GOLD_U), ('s', SILVER_U)):
        for side in ('buy', 'sell'):
            dm = last.get(f'm.last_{side}_{metal}', {})
            ms = sorted(dm)
            wk = {}
            for j in range(1, len(ms)):
                y0, m0 = ms[j - 1]
                y1, m1 = ms[j]
                wk[ms[j]] = (dm[ms[j]] - dm[ms[j - 1]]) / (((y1 - y0) * 12 + (m1 - m0)) * 52 / 12) / u
            S[f'm.{side}w_{metal}'] = ser(wk)
        S[f'k.fill_{metal}'] = ser({
            m: sum(f * b for f, b in fills[m][metal]) / sum(b for _, b in fills[m][metal])
            for m in fills if fills[m][metal]
        })
        S[f'k.short_{metal}'] = ser({
            m: sum(1 for f, _ in fills[m][metal] if f < 0.99)
            for m in fills if fills[m][metal]
        })

    # Lost months detection
    oc = [x for x in S.get('o.countries') or [] if x]
    lost = []
    if oc:
        med = sorted(oc)[len(oc) // 2]
        g = S.get('a.gdp') or []

        def gdp_dip(j):
            if j <= 0 or j + 1 >= len(g) or not g[j] or not g[j - 1] or not g[j + 1]:
                return False
            return g[j] < 0.9 * min(g[j - 1], g[j + 1])

        for j, x in enumerate(S['o.countries']):
            if x is not None and (x < 0.8 * med or gdp_dip(j)):
                lost.append(S['t'][j])
                for k in list(S):
                    if k.startswith('a.') or k in ('o.countries', 'o.markets'):
                        S[k][j] = None
    chk['lost'] = [f'{int(x)}.{round((x - int(x)) * 12) + 1:02d}' for x in lost]

    # Join sequential renames only; NEVER merge simultaneous revolutions/rebellions sharing a tag!
    t0 = months[0] if months else None
    new = [c for c, m in first_seen.items() if t0 and m > (t0[0], t0[1] + 2 if t0[1] <= 10 else 12)]
    gone = [c for c, m in last_seen.items() if months and m < months[-1]]
    start = [c for c in gdp0 if c not in new]
    joined = {}

    def stems(name):
        return {w.lower()[:5] for w in re.findall(r'[А-Яа-яЁёA-Za-z]{5,}', name)} - GENERIC

    def months_apart(a, b):
        return abs((a[0] - b[0]) * 12 + a[1] - b[1])

    def is_sequential_rename(parent, child):
        if parent not in gone:
            return False
        if months_apart(last_seen[parent], first_seen[child]) > 2:
            return False
        m_parent = set(cty[parent].get('gdp', {}).keys())
        m_child = set(cty[child].get('gdp', {}).keys())
        # Allow at most 1 boundary transition month; simultaneous civil wars overlap across months
        return len(m_parent & m_child) <= 1

    for c in new:
        same = [p for p in start if tags.get(c) and tags.get(p) == tags.get(c)]
        if same:
            seq = [p for p in same if is_sequential_rename(p, c)]
            if seq:
                joined[c] = seq[0]
            else:
                # Coexisting country with same tag (revolution/uprising): keep separate and mark tag distinct
                tags[c] = f'{tags[c]}#rebel'
            continue
        best, best_score = None, 0
        for p in start:
            if not is_sequential_rename(p, c):
                continue
            shared = sum(1 for st in stems(c) if st in p.lower())
            if not shared:
                continue
            score = shared + 3 + gdp0.get(p, 0) * 1e-12
            if score > best_score:
                best, best_score = p, score
        if best:
            joined[c] = best

    for c, parent in joined.items():
        for k in set(cty[c]) | set(cty[parent]):
            a, b = cty[parent].get(k, {}), cty[c].get(k, {})
            ga, gb = cty[parent].get('gdp', {}), cty[c].get('gdp', {})
            for m, v in b.items():
                if k in RATIO_KEYS:
                    wa, wb = ga.get(m, 0), gb.get(m, 0)
                    if m in a and wa + wb > 0:
                        a[m] = (a[m] * wa + v * wb) / (wa + wb)
                    elif m not in a:
                        a[m] = v
                else:
                    a[m] = a.get(m, 0) + v
            cty[parent][k] = a
        for k, dm in cavg[c].items():
            for m, vs in dm.items():
                pv = cavg[parent][k][m]
                if pv and vs:
                    cavg[parent][k][m] = [sum(pv) / len(pv) + sum(vs) / len(vs)]
                elif vs:
                    cavg[parent][k][m] = list(vs)
        for k, v in allc.get(c, {}).items():
            if isinstance(v, float) and k not in RATIO_KEYS and last_seen.get(c) == last_seen.get(parent):
                allc[parent][k] = allc[parent].get(k, 0) + v
        if c in cty_d_leak:
            cty_d_leak[parent] = cty_d_leak.get(parent, 0.0) + cty_d_leak.pop(c)
        if c in cty_d_gap:
            cty_d_gap[parent] = cty_d_gap.get(parent, 0.0) + cty_d_gap.pop(c)

    for c, parent in joined.items():
        renamed = parent in gone and months_apart(last_seen[parent], first_seen[c]) <= 2
        if renamed and tags.get(c) and tags.get(c) == tags.get(parent) and c in leak:
            a, b = leak.setdefault(parent, dict(leak[c])), leak.pop(c)
            for k, v in b.items():
                if k not in ('first', 'first_at', 'jump', 'jump_at'):
                    a[k] = v
            if abs(b.get('jump', 0)) > abs(a.get('jump', 0)):
                a['jump'], a['jump_at'] = b['jump'], b['jump_at']
        cty.pop(c, None)
        cavg.pop(c, None)
        gdp0.pop(c, None)
        if c in allc and parent in allc:
            allc.pop(c)

    # Unified latest full-date snapshots (no mixing of disappeared funds/countries from earlier months)
    def _latest_full_snapshot(by_date):
        if not by_date:
            return None, {}
        max_n = max(len(v) for v in by_date.values())
        thr = max(1, int(max_n * 0.5))
        def _dt_key(dt):
            y, m = ym(dt) or (0, 0)
            return (y, m, day_num(dt))
        full_dates = sorted((dt for dt, v in by_date.items() if len(v) >= thr), key=_dt_key)
        dt = full_dates[-1] if full_dates else max(by_date.keys(), key=_dt_key)
        return dt, dict(by_date[dt])

    _, fd_last = _latest_full_snapshot(fd_by_date)
    _, allc_final = _latest_full_snapshot(allc_by_date)
    for c, parent in joined.items():
        if c in allc_final and parent in allc_final:
            allc_final.pop(c, None)

    # Build per-country monthly series for EVERY country with the model!
    # Rank end-of-run economies and top-12 strictly on the unified final full date (allc_final).
    gdp_end = {c: d.get('gdp', 0) for c, d in allc_final.items()}
    live_countries = sorted(allc_final.keys(), key=lambda c: -gdp_end.get(c, 0))
    dead_countries = sorted((c for c in allc.keys() if c not in allc_final), key=lambda c: -allc[c].get('gdp', 0))
    all_countries = live_countries + dead_countries
    big = [c for c in sorted(gdp0, key=lambda c: -gdp0[c]) if c in allc_final][:6]
    for c in live_countries:
        if len(big) >= 12:
            break
        if c not in big:
            big.append(c)

    # Compact per-country series dict for ALL countries (only plotted non-zero keys, r3 + trimmed trailing None)
    PLOT_CTY_KEYS = (
        'gdp', 'treasury', 'debt', 'credit', 'bonds_abroad', 'deposits', 'loans', 'bkcap', 'pool',
        'cbdebt', 'cbm', 'savings', 'popm', 'comp_dep', 'bcash', 'm0', 'm1', 'm2', 'm3', 'cash_want',
        'liab_conv', 'res_conv', 'popm_share', 'popm_target', 'base_rate', 'ib_rate', 'grate', 'infl',
        'price', 'cover', 'trust', 'radical', 'loyalist', 'panic', 'inc', 'exp', 'govlv', 'privlv',
    )

    def ser_c(dm, nd=None):
        v = [None] * len(months)
        has_nz = False
        for m, x in dm.items():
            if m in idx and x is not None and math.isfinite(x):
                val = round(x, nd) if nd is not None else r3(x)
                if val == int(val):
                    val = int(val)
                v[idx[m]] = val
                if val != 0:
                    has_nz = True
        if not has_nz:
            return None
        while v and v[-1] is None:
            v.pop()
        return v

    C = {}
    for c in all_countries:
        cc = {}
        for k in PLOT_CTY_KEYS:
            dm = cty[c].get(k)
            if dm:
                arr = ser_c(dm, 4 if k in ('base_rate', 'ib_rate', 'grate', 'infl') else None)
                if arr is not None:
                    cc[k] = arr
        # If M0 wasn't logged via EFW|acc, estimate M0 = max(0, savings - deposits)
        if 'm0' not in cc and 'savings' in cty[c] and 'deposits' in cty[c]:
            m0_est = {m: max(0.0, cty[c]['savings'][m] - cty[c]['deposits'].get(m, 0.0)) for m in cty[c]['savings']}
            arr = ser_c(m0_est)
            if arr is not None:
                cc['m0_est'] = arr
        # Compute YoY inflation from price if infl wasn't logged
        if 'infl' not in cc and 'price' in cty[c]:
            pr = cty[c]['price']
            inf_est = {}
            for m, pval in pr.items():
                prev_m = (m[0] - 1, m[1])
                if prev_m in pr and pr[prev_m] > 0:
                    inf_est[m] = (pval / pr[prev_m]) - 1.0
            if inf_est:
                arr = ser_c(inf_est, 4)
                if arr is not None:
                    cc['infl'] = arr
        # Add EFX series (only plotted keys, non-zero)
        for k in ('strength', 'gpm', 'std', 'crisis', 'clr_metal', 'clr_hume', 'clr_paid', 'clr_got', 'clr_debt'):
            dm = efx_mo.get(c, {}).get(k)
            if dm:
                arr = ser_c(dm)
                if arr is not None:
                    cc['fx_' + k] = arr
        # Add bank_book aggregated by kind & total
        if c in bk_mo:
            bk_kinds = {}
            tot_rate_w, tot_lrate_w, tot_lv_w = defaultdict(float), defaultdict(float), defaultdict(float)
            for mo_k, kd in bk_mo[c].items():
                for kind, vals in kd.items():
                    kd_d = bk_kinds.setdefault(kind, defaultdict(dict))
                    for f_k in ('bonds', 'inc_month', 'exp', 'woff'):
                        if f_k in vals:
                            kd_d[f_k][mo_k] = vals[f_k]
                    if vals.get('_lv_w', 0) > 0:
                        kd_d['rate'][mo_k] = vals['_rate_w'] / vals['_lv_w']
                        kd_d['lrate'][mo_k] = vals['_lrate_w'] / vals['_lv_w']
                        tot_rate_w[mo_k] += vals['_rate_w']
                        tot_lrate_w[mo_k] += vals['_lrate_w']
                        tot_lv_w[mo_k] += vals['_lv_w']
            bk_clean = {}
            for kind, fdict in bk_kinds.items():
                kd_out = {}
                for fk, dm in fdict.items():
                    arr = ser_c(dm, 4 if fk in ('rate', 'lrate') else None)
                    if arr is not None:
                        kd_out[fk] = arr
                if kd_out:
                    bk_clean[kind] = kd_out
            if bk_clean:
                cc['_bk'] = bk_clean
            if tot_lv_w:
                arr_dr = ser_c({m: tot_rate_w[m] / w for m, w in tot_lv_w.items() if w > 0}, 4)
                arr_lr = ser_c({m: tot_lrate_w[m] / w for m, w in tot_lv_w.items() if w > 0}, 4)
                if arr_dr is not None:
                    cc['dep_rate'] = arr_dr
                if arr_lr is not None:
                    cc['lrate'] = arr_lr
        # Bank credit overhang / crunch proxy
        if c in cavg and 'bk_over' in cavg[c]:
            arr_ov = ser_c({m: sum(v) / len(v) for m, v in cavg[c]['bk_over'].items() if v})
            if arr_ov is not None:
                cc['bk_over'] = arr_ov
        # Add fund monthly
        if c in fd_mo:
            fd_out = {}
            for fk in ('assets', 'equity', 'debt', 'dep', 'pnl', 'arb', 'inc', 'exp'):
                dm = fd_mo[c].get(fk)
                if dm:
                    arr = ser_c(dm)
                    if arr is not None:
                        fd_out[fk] = arr
            if fd_out:
                cc['_fd'] = fd_out
        if c in co_distress_mo:
            arr = ser_c(co_distress_mo[c])
            if arr is not None:
                cc['co_distress'] = arr
        # Add holder losses (u/m/l + p for 4th class peasants)
        if c in hl_mo:
            for ci, cname in ((0, 'u'), (1, 'm'), (2, 'l'), (4, 'p')):
                arr = ser_c({m: v[ci] for m, v in hl_mo[c].items()})
                if arr is not None:
                    cc['hl_' + cname] = arr
        C[c] = cc

    # World weighted aggregates for Tab 5 (Rates & Inflation) and Tab 7 (Trust, Radicals & Panics)
    w_infl, w_grate, w_real, w_lrate, w_drate = {}, {}, {}, {}, {}
    w_trust, w_trust_min, w_rad, w_panic_cnt, w_co_dist, w_crunch_cnt = {}, {}, {}, {}, {}, {}
    big_set = set(big[:12])
    for m in months:
        g_inf_num = g_inf_den = g_gr_num = g_gr_den = 0.0
        bk_lr_num = bk_dr_num = bk_lv_den = 0.0
        tr_num = tr_den = rad_num = rad_den = 0.0
        t_min = None
        p_cnt = c_dist = cr_cnt = 0
        for c in all_countries:
            cd = cty[c]
            gw = max(0.0, cd.get('gdp', {}).get(m, 0.0))
            if gw > 0:
                iv = cd.get('infl', {}).get(m)
                if iv is not None and math.isfinite(iv):
                    g_inf_num += iv * gw
                    g_inf_den += gw
                gv = cd.get('grate', {}).get(m)
                if gv is not None and math.isfinite(gv):
                    g_gr_num += gv * gw
                    g_gr_den += gw
                tv = cd.get('trust', {}).get(m)
                if tv is not None and math.isfinite(tv):
                    tr_num += tv * gw
                    tr_den += gw
                    if c in big_set and (t_min is None or tv < t_min):
                        t_min = tv
                rv = cd.get('radical', {}).get(m)
                if rv is not None and math.isfinite(rv):
                    rad_num += rv * gw
                    rad_den += gw
            if cd.get('panic', {}).get(m, 0) > 0:
                p_cnt += 1
            cdi = co_distress_mo.get(c, {}).get(m, 0)
            c_dist += cdi
            ov_list = cavg.get(c, {}).get('bk_over', {}).get(m)
            has_ov = bool(ov_list and (sum(ov_list) / len(ov_list)) > 0)
            if cdi > 0 or has_ov or cd.get('panic', {}).get(m, 0) > 0:
                cr_cnt += 1
            if c in bk_mo and m in bk_mo[c]:
                for vals in bk_mo[c][m].values():
                    lvw = vals.get('_lv_w', 0.0)
                    if lvw > 0:
                        bk_dr_num += vals.get('_rate_w', 0.0)
                        bk_lr_num += vals.get('_lrate_w', 0.0)
                        bk_lv_den += lvw
        if g_inf_den > 0:
            w_infl[m] = g_inf_num / g_inf_den
        if g_gr_den > 0:
            w_grate[m] = g_gr_num / g_gr_den
        if bk_lv_den > 0:
            w_drate[m] = bk_dr_num / bk_lv_den
            w_lrate[m] = bk_lr_num / bk_lv_den
            if m in w_infl:
                w_real[m] = w_lrate[m] - w_infl[m]
        if tr_den > 0:
            w_trust[m] = tr_num / tr_den
        if t_min is not None:
            w_trust_min[m] = t_min
        if rad_den > 0:
            w_rad[m] = rad_num / rad_den
        w_panic_cnt[m] = p_cnt
        w_co_dist[m] = c_dist
        w_crunch_cnt[m] = cr_cnt

    S['a.infl_w'] = ser(w_infl, 4)
    S['a.grate_w'] = ser(w_grate, 4)
    S['a.real_w'] = ser(w_real, 4)
    S['a.lrate_w'] = ser(w_lrate, 4)
    S['a.drate_w'] = ser(w_drate, 4)
    S['a.trust_w'] = ser(w_trust, 4)
    S['a.trust_min'] = ser(w_trust_min, 4)
    S['a.rad_w'] = ser(w_rad, 4)
    S['a.panic_cnt'] = ser(w_panic_cnt)
    S['a.co_distress'] = ser(w_co_dist)
    S['a.crunch_cnt'] = ser(w_crunch_cnt)

    # World-level EFF gross flows + per-country EFF gross flows
    EFF_W = {}
    for asset, dmap in eff_world.items():
        EFF_W[asset] = {}
        for dkey, mmap in dmap.items():
            EFF_W[asset][dkey] = {
                'v': ser({m: x[0] for m, x in mmap.items()}),
                'm': ser({m: x[1] for m, x in mmap.items()}) if any(x[1] for x in mmap.values()) else None,
            }
    EFF_C = {}
    for tg, amap in eff_tag.items():
        cname = tag_to_name.get(tg, tg)
        if cname in joined:
            cname = joined[cname]
        cd = EFF_C.setdefault(cname, {})
        for asset, dmap in amap.items():
            ad = cd.setdefault(asset, {})
            for dkey, mmap in dmap.items():
                ad[dkey] = {
                    'v': ser({m: x[0] for m, x in mmap.items()}),
                    'm': ser({m: x[1] for m, x in mmap.items()}) if any(x[1] for x in mmap.values()) else None,
                }

    # Exchanges
    xs = sorted(xlast, key=lambda c: -xtot[c])
    X = {c: {k: ser(dm) for k, dm in xch[c].items()} for c in xs[:12]}
    for c in xs:
        xlast[c]['_total'] = xtot[c]

    # Speed: try ld_speed first, fallback to raw_speed_pts
    S['spd'] = []
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from datetime import date as _date
        from vic3tools import logs as ld_speed
        pts = sorted(ld_speed.speed_points(run_dir))
        g_lim = _date(lim[0], lim[1], 28).toordinal()
        pts = [x for x in pts if _date(1836, 2, 1).toordinal() <= x[0] <= g_lim]
        by_q = defaultdict(list)
        for g_ord, sec in pts:
            d_obj = _date.fromordinal(g_ord)
            by_q[(d_obj.year, (d_obj.month - 1) // 3)].append((g_ord, sec))
        for (y, q), qp in sorted(by_q.items()):
            sl = ld_speed.slope(qp)
            if sl is not None and sl > 0:
                S['spd'].append([round(y + q / 4 + 0.125, 3), round(sl, 2)])
    except Exception:
        pass
    if not S['spd'] and len(raw_speed_pts) >= 4:
        from datetime import date as _date
        by_q = defaultdict(list)
        for g_ord, sec in sorted(raw_speed_pts):
            d_obj = _date.fromordinal(g_ord)
            by_q[(d_obj.year, (d_obj.month - 1) // 3)].append((g_ord, sec))
        for (y, q), qp in sorted(by_q.items()):
            if len(qp) >= 2 and qp[-1][0] > qp[0][0]:
                sl = (qp[-1][1] - qp[0][1]) / ((qp[-1][0] - qp[0][0]) / 30.4375)
                if 0 < sl < 3600:
                    S['spd'].append([round(y + q / 4 + 0.125, 3), round(sl, 2)])

    # Active branches table (last month)
    br_last_rows = br_rows_by_mo.get(br_last_mo, [])[:80] if br_last_mo else []

    # Top companies table (last snapshot across countries)
    co_top = {}
    for c, cmap in co_last_by_cty.items():
        co_top[c] = sorted(cmap.values(), key=lambda r: -(r.get('levels', 0) * 1000 + r.get('acc', 0)))[:15]

    # Sort crises
    crises.sort(key=lambda x: x[0])
    crises_out = [[dt_s, c, kind, sev, det, cbl] for _, dt_s, _, c, kind, sev, det, cbl in crises[:300]]

    # Monetary unions summary
    mu_rows = []
    for c, md in sorted(mu_state.items(), key=lambda kv: (kv[1].get('union', 0), -kv[1].get('head', 0), kv[0])):
        mu_rows.append({
            'country': c,
            'union': int(md.get('union', 0)),
            'head': int(md.get('head', 0)),
            'std': int(md.get('std', 0)),
            'parity': round(md.get('parity', 0), 4),
            'cover': round(md.get('cover', 0), 3),
            'code': md.get('code', ''),
            'date': md.get('_date', ''),
        })
    mu_ev_out = [[dt_s, c, kind, det] for _, dt_s, _, c, kind, det in sorted(mu_events, key=lambda x: x[0])[:120]]

    # Profile CSV
    prof_path = find_profile_csv(run_dir, profile_arg)
    profile = read_profile_csv(prof_path) if prof_path else None

    # Compact end snapshot (only fields shown in KPIs, drift banner, and rates badge)
    END_KEYS = (
        'gdp', 'm2', 'treasury', 'debt', 'inc', 'exp', 'pool', 'bkcap', 'deposits', 'loans',
        'savings', 'popm', 'base_rate', 'ib_rate', 'grate', 'rate_src', 'std',
    )
    end_dict = {}
    for c in live_countries:
        src_d = allc_final[c]
        d = {}
        for k in END_KEYS:
            if k in src_d and src_d[k] is not None:
                v = r4(src_d[k])
                if v != 0 or k in ('rate_src', 'std'):
                    d[k] = v
        if gdp0.get(c, 0):
            d['_gdp0'] = r4(gdp0[c])
        if tags.get(c):
            d['_tag'] = tags[c]
        if c in cty_d_leak:
            d['_d_leak'] = int(round(cty_d_leak[c]))
        if c in cty_d_gap:
            d['_d_gap'] = int(round(cty_d_gap[c]))
        end_dict[c] = d

    run_name = os.path.basename(run_dir)
    if run_name == 'normalized':
        run_name = os.path.basename(os.path.dirname(run_dir))

    return dict(
        run=run_name,
        until=until,
        chk=chk,
        S=S,
        C=C,
        X=X,
        big=big,
        countries=all_countries,
        tags=tags,
        end=end_dict,
        xend={c: xlast[c] for c in xs},
        fd_last=fd_last,
        bk_last={c: bk_last_books[c] for c in bk_last_books},
        br_last=br_last_rows,
        co_top=co_top,
        eff_w=EFF_W,
        eff_c=EFF_C,
        has_eff=has_eff_new,
        crises=crises_out,
        mu_rows=mu_rows,
        mu_events=mu_ev_out,
        profile=profile,
        new=new,
        gone=gone,
        joined=joined,
        err=read_errors(run_dir),
        leak=dict(sorted(leak.items(), key=lambda kv: -abs(kv[1].get('last', 0)))[:25]),
        rest={k: dict(sorted(v.items(), key=lambda kv: -abs(kv[1]))[:12]) for k, v in rest_cty.items()},
        rest_top={k: [(dt_s, c, round(v)) for _, dt_s, c, v in sorted(w, reverse=True)[:10]] for k, w in rest_week.items()},
        mkt=mkt_rows,
        mkt_world=mkt_world,
        gap=dict(sorted(gap_cty.items(), key=lambda kv: kv[1])[:12]),
        wjumps=[(dt_s, v, [(c, round(dw)) for _, c, dw in week_top.get(dt_s, [])])
                for dt_s, v, _ in sorted(world_week, key=lambda x: -abs(x[1]))[:15]],
    )


def last_of(v):
    for x in reversed(v or []):
        if x is not None:
            return x
    return None


def first_of(v):
    for x in v or []:
        if x is not None:
            return x
    return None


def yearly(t, v, f='last'):
    out = {}
    for x, y in zip(t, v or []):
        if y is None:
            continue
        out.setdefault(int(x), []).append(y)
    return {y: (vs[-1] if f == 'last' else sum(vs) / len(vs) if f == 'avg' else sum(vs)) for y, vs in out.items()}


def ops_year(S):
    return {k: yearly(S['t'], S.get(k), 'avg') for k, _ in OPS}


def ops_index(S):
    res = []
    for k, name in OPS:
        y = yearly(S['t'], S.get(k), 'avg')
        ys = sorted(y)
        if len(ys) < 2 or not y[ys[0]]:
            continue
        res.append([name, [[yy + 0.5, round(y[yy] / y[ys[0]], 3)] for yy in ys]])
    return res


# ---------------------------------------------------------------------------------------------------------------------
# HTML / CSS / JS Self-Contained Dashboard
# ---------------------------------------------------------------------------------------------------------------------

CSS = """
:root{
  --bg:#f8f7f4;--card:#ffffff;--fg:#181816;--mut:#626058;--rule:#e4e1d8;--grid:#efede7;--chip:#f1efe9;--hover:#f4f2ec;
  --s1:#1d63b8;--s2:#c84b20;--s3:#157a55;--s4:#b37400;--s5:#a63865;--s6:#2d7a2d;--s7:#6558c4;--s8:#c74343;
  --ok:#157a55;--ok-bg:#e8f6ef;--warn:#9e6600;--warn-bg:#fef5e1;--bad:#b83824;--bad-bg:#fdece8;
  --info:#1d63b8;--info-bg:#e9f2fc;
  --disp:Georgia,"Charter","Times New Roman",serif;
  --body:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  --mono:ui-monospace,"Cascadia Mono","Consolas",monospace;
  --radius:8px;--shadow:0 1px 3px rgba(0,0,0,.04);
}
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]){
    --bg:#131312;--card:#1c1c1a;--fg:#f1efe9;--mut:#a6a399;--rule:#2d2c28;--grid:#242320;--chip:#262522;--hover:#23221f;
    --s1:#4c97f0;--s2:#e86b3a;--s3:#29b580;--s4:#dfa024;--s5:#e06296;--s6:#46b846;--s7:#9c90f2;--s8:#f07070;
    --ok:#36c286;--ok-bg:#142d22;--warn:#e5b23e;--warn-bg:#2e2512;--bad:#f07b65;--bad-bg:#331a16;
    --info:#5aa2f5;--info-bg:#16263a;
  }
}
:root[data-theme="dark"]{
  --bg:#131312;--card:#1c1c1a;--fg:#f1efe9;--mut:#a6a399;--rule:#2d2c28;--grid:#242320;--chip:#262522;--hover:#23221f;
  --s1:#4c97f0;--s2:#e86b3a;--s3:#29b580;--s4:#dfa024;--s5:#e06296;--s6:#46b846;--s7:#9c90f2;--s8:#f07070;
  --ok:#36c286;--ok-bg:#142d22;--warn:#e5b23e;--warn-bg:#2e2512;--bad:#f07b65;--bad-bg:#331a16;
  --info:#5aa2f5;--info-bg:#16263a;
  color-scheme:dark;
}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--fg);font:14.5px/1.52 var(--body);margin:0;-webkit-font-smoothing:antialiased}
header.top{position:sticky;top:0;z-index:30;background:var(--card);border-bottom:1px solid var(--rule);padding:10px 20px;box-shadow:var(--shadow)}
.top-in{max-width:1260px;margin:0 auto;display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;justify-content:space-between}
.brand{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.brand h1{font:700 1.2rem/1.2 var(--disp);margin:0;letter-spacing:-.01em}
.brand .meta{font:12px var(--mono);color:var(--mut)}
.controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.search-wrap{position:relative}
.search-wrap input{font:13px var(--body);padding:5px 10px;border:1px solid var(--rule);border-radius:6px;background:var(--bg);color:var(--fg);width:230px}
.search-wrap input:focus{outline:2px solid var(--s1);outline-offset:1px}
.dd{position:absolute;top:100%;left:0;right:0;max-height:280px;overflow-y:auto;background:var(--card);border:1px solid var(--rule);border-radius:6px;box-shadow:0 8px 24px rgba(0,0,0,.16);z-index:50;margin-top:4px;display:none}
.dd.open{display:block}
.dd div{padding:6px 10px;cursor:pointer;font-size:13px;display:flex;justify-content:space-between;gap:8px;border-bottom:1px solid var(--grid)}
.dd div:hover,.dd div.act{background:var(--hover)}
.dd .tg{font:11px var(--mono);color:var(--mut)}
.chips{display:flex;flex-wrap:wrap;gap:4px}
.chip{font:600 12px var(--mono);padding:4px 9px;border-radius:999px;border:1px solid var(--rule);background:var(--chip);color:var(--fg);cursor:pointer;transition:.12s}
.chip:hover{border-color:var(--mut)}
.chip[aria-pressed="true"]{background:var(--fg);color:var(--bg);border-color:var(--fg)}
.theme-btn{font:12.5px var(--body);padding:5px 10px;border-radius:6px;border:1px solid var(--rule);background:var(--chip);color:var(--fg);cursor:pointer}
main{max-width:1260px;margin:0 auto;padding:18px 20px 60px}

/* Traffic Light Strip */
.tl-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(195px,1fr));gap:10px;margin-bottom:12px}
.tl-card{background:var(--card);border:1px solid var(--rule);border-left:4px solid var(--mut);border-radius:var(--radius);padding:10px 13px;box-shadow:var(--shadow)}
.tl-card.ok{border-left-color:var(--ok)}.tl-card.warn{border-left-color:var(--warn)}.tl-card.bad{border-left-color:var(--bad)}.tl-card.info{border-left-color:var(--info)}
.tl-lbl{font:600 11px var(--body);text-transform:uppercase;letter-spacing:.05em;color:var(--mut)}
.tl-val{font:700 1.25rem/1.25 var(--mono);margin:3px 0 2px;font-variant-numeric:tabular-nums}
.tl-card.ok .tl-val{color:var(--ok)}.tl-card.warn .tl-val{color:var(--warn)}.tl-card.bad .tl-val{color:var(--bad)}
.tl-sub{font-size:12px;color:var(--mut);line-height:1.35}

.sep-banner{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:16px}
@media (max-width:820px){.sep-banner{grid-template-columns:1fr}}
.diag-box{background:var(--card);border:1px solid var(--rule);border-radius:var(--radius);padding:11px 14px;box-shadow:var(--shadow)}
.diag-box.drift{border-top:3px solid var(--warn)}
.diag-box.gap{border-top:3px solid var(--info)}
.diag-head{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:4px}
.diag-title{font:700 13px var(--body)}
.badge{display:inline-block;font:600 11px var(--mono);padding:2px 7px;border-radius:4px}
.b-ok{background:var(--ok-bg);color:var(--ok)}.b-warn{background:var(--warn-bg);color:var(--warn)}.b-bad{background:var(--bad-bg);color:var(--bad)}.b-info{background:var(--info-bg);color:var(--info)}
.diag-nums{font:700 1.05rem var(--mono);margin:2px 0 4px}
.diag-note{font-size:12px;color:var(--mut);margin:0}

/* Tabs */
nav.tabs{display:flex;flex-wrap:wrap;gap:4px;border-bottom:1px solid var(--rule);margin-bottom:18px;padding-bottom:6px}
nav.tabs button{font:600 13px var(--body);padding:6px 12px;border:1px solid transparent;border-radius:6px;background:transparent;color:var(--mut);cursor:pointer}
nav.tabs button:hover{color:var(--fg);background:var(--chip)}
nav.tabs button.active{background:var(--fg);color:var(--bg)}
.panel{display:none}.panel.active{display:block}

/* Cards & Grid */
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-bottom:14px}
.grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-bottom:14px}
@media (max-width:960px){.grid2,.grid3{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--rule);border-radius:var(--radius);padding:14px 16px;margin-bottom:14px;box-shadow:var(--shadow)}
.card h2{font:700 1.1rem var(--disp);margin:0 0 4px}
.card h3{font:700 .95rem var(--body);margin:0 0 6px}
.lead{font-size:13px;color:var(--mut);margin:0 0 10px;max-width:85ch}

/* KPI row */
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:8px;margin-bottom:12px}
.kpi{background:var(--bg);border:1px solid var(--rule);border-radius:6px;padding:8px 10px}
.kpi .kl{font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em}
.kpi .kv{font:700 1.05rem var(--mono);margin-top:2px;font-variant-numeric:tabular-nums}
.kpi .ks{font-size:11.5px;color:var(--mut);margin-top:1px}

/* Charts */
.chart{position:relative;margin-top:6px}
.chart svg{width:100%;height:auto;display:block;overflow:visible}
.ax{fill:var(--mut);font:10.5px var(--mono)}
.gl{stroke:var(--grid);stroke-width:1}.zl{stroke:var(--mut);stroke-width:1;opacity:.6}
.cut{stroke:var(--mut);stroke-dasharray:3 4}
.ln{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.leg{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:12px;color:var(--mut);margin-top:6px}
.leg span{cursor:pointer;user-select:none;display:inline-flex;align-items:center;gap:5px}
.leg span.off{opacity:.35;text-decoration:line-through}
.leg i{display:inline-block;width:12px;height:3px;border-radius:2px}
.tip{position:absolute;pointer-events:none;background:var(--card);border:1px solid var(--rule);border-radius:6px;padding:7px 9px;font:11.5px/1.45 var(--mono);color:var(--fg);box-shadow:0 4px 16px rgba(0,0,0,.18);white-space:nowrap;z-index:20}

/* Tables */
.tw{overflow-x:auto;margin-top:6px}
table{border-collapse:collapse;width:100%;font-size:12.8px}
th,td{padding:5px 8px;border-bottom:1px solid var(--rule);text-align:left;vertical-align:top}
th{font:600 11px var(--body);text-transform:uppercase;letter-spacing:.04em;color:var(--mut);background:var(--bg);position:sticky;top:0}
td.n,th.n{font-family:var(--mono);text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr:hover td{background:var(--hover)}
code{font:.88em var(--mono);background:var(--chip);padding:1px 4px;border-radius:3px}

/* Horizontal bars (CPU profile) */
.bar-row{display:grid;grid-template-columns:230px 1fr 120px;gap:10px;align-items:center;padding:5px 0;border-bottom:1px solid var(--grid);font-size:12.5px}
@media (max-width:720px){.bar-row{grid-template-columns:1fr}}
.bar-track{background:var(--grid);height:14px;border-radius:4px;overflow:hidden}
.bar-fill{height:100%;border-radius:4px}
.bar-fork{background:var(--s1)}.bar-psc{background:var(--s4)}.bar-van{background:var(--mut)}
.note{margin-top:8px;padding:7px 10px;border-left:3px solid var(--rule);background:var(--bg);border-radius:0 6px 6px 0;font-size:12px;color:var(--mut);line-height:1.45}
.note .formula{display:block;margin-top:3px;font:600 11.5px var(--mono);color:var(--fg)}
.prof-sub-h{margin:16px 0 6px;font:700 .95rem var(--body);color:var(--fg)}
.ref-lbl{fill:var(--bad);font:600 10px var(--mono)}

/* Sub-pills */
.subpills{display:flex;flex-wrap:wrap;gap:5px;margin-bottom:10px}
.subpills button{font:600 12px var(--body);padding:4px 10px;border-radius:999px;border:1px solid var(--rule);background:var(--chip);color:var(--fg);cursor:pointer}
.subpills button.active{background:var(--s1);color:#fff;border-color:var(--s1)}
.more-btn{margin-top:8px;font:600 12px var(--body);padding:5px 12px;border-radius:6px;border:1px solid var(--rule);background:var(--chip);color:var(--fg);cursor:pointer}
.more-btn:hover{border-color:var(--mut)}
tr.xrow[hidden]{display:none}
.empty{color:var(--mut);font-size:13px;padding:12px 0}
"""

JS = r"""
const COLS=['--s1','--s2','--s3','--s4','--s5','--s6','--s7','--s8'];
let T, X0, X1;

let CUR='WORLD';
let CUR_SUBJ='all';
let CUR_ASSET='gold';
const ASSET_LABELS={
  gold:'Золото (gold)',silver:'Серебро (silver)',notes:'Банкноты (notes)',dep:'Вклады (dep)',
  bond:'Облигации (bond)',units:'Паи фондов (units)',cc:'Потребкредит (cc)',bc:'Деловой кредит (bc)',
  loan:'Межбанк / ЦБ / фонды (loan)',investment:'Инвестиции / переоценка (investment)'
};
const ASSET_SHORT={
  gold:'Золото',silver:'Серебро',notes:'Банкноты',dep:'Вклады',bond:'Облигации',
  units:'Паи фондов',cc:'Потребкредит',bc:'Дел. кредит',loan:'Кредиты ЦБ/фондов',investment:'Инвестиции'
};
const ASSET_ORDER=['gold','silver','notes','dep','bond','units','cc','bc','loan','investment'];
let CUR_XCH;
let CUR_CRISIS_TYPE='all';
let CUR_PROF_VIEW='overview';
let CUR_RATE_METRIC='base_rate';
let CUR_FX_METRIC='strength';

function fms(v){
  if(v==null||!isFinite(v))return '—';
  return Number(v).toFixed(2);
}

function fx(v){
  if(v==null||!isFinite(v))return '—';
  const a=Math.abs(v);
  if(a<1e-9)return '0';
  return (a>=1000?v.toFixed(0):a>=10?v.toFixed(1):a>=1?v.toFixed(2):v.toFixed(3)).replace('.',',');
}
function fm(v){
  if(v==null||!isFinite(v))return '—';
  const a=Math.abs(v);
  if(a>=1e9)return (v/1e9).toFixed(2).replace('.',',')+' млрд';
  if(a>=1e6)return (v/1e6).toFixed(2).replace('.',',')+' млн';
  if(a>=1e4)return (v/1e3).toFixed(0).replace('.',',')+' тыс.';
  if(a>=100)return v.toFixed(0);
  if(a>=1)return v.toFixed(2).replace('.',',');
  if(a===0)return '0';
  return v.toFixed(3).replace('.',',');
}
function fpct(v,d=1){if(v==null||!isFinite(v))return '—';return (v*100).toFixed(d).replace('.',',')+'%';}
function lastVal(arr){if(!arr)return null;for(let i=arr.length-1;i>=0;i--)if(arr[i]!=null)return arr[i];return null;}
function ptsFrom(arr,scale=1){
  if(!arr)return [];
  const out=[];
  for(let i=0;i<Math.min(T.length,arr.length);i++){
    if(arr[i]!=null&&isFinite(arr[i]))out.push([T[i],arr[i]*scale]);
  }
  return out;
}
function diffPts(a,b,scale=1){
  if(!a)return [];
  const out=[];
  for(let i=0;i<Math.min(T.length,a.length);i++){
    if(a[i]!=null){const bv=(b&&b[i]!=null)?b[i]:0;out.push([T[i],(a[i]-bv)*scale]);}
  }
  return out;
}
function cumPts(arr,scale=1){
  if(!arr)return [];
  const out=[];let acc=0;
  for(let i=0;i<Math.min(T.length,arr.length);i++){
    if(arr[i]==null||T[i]<T[0]+0.08)continue;
    acc+=arr[i];out.push([T[i],acc*scale]);
  }
  return out;
}
function nice(lo,hi){
  const span=(hi-lo)||1;
  const step=Math.pow(10,Math.floor(Math.log10(span/4)));
  const m=([1,2,2.5,5,10].find(k=>span/(k*step)<=6)||10)*step;
  return {lo:Math.floor(lo/m)*m,hi:Math.ceil(hi/m)*m,step:m};
}
function escH(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}

function drawChart(id,cfg){
  const el=document.getElementById(id);
  if(!el)return;
  const allSer=(cfg.series||[]).map((s,i)=>({name:s[0],pts:s[1]||[],col:COLS[i%8],hidden:false})).filter(s=>s.pts.length>0);
  if(!allSer.length){el.innerHTML='<div class="empty">Нет данных в этом прогоне для выбранного субъекта.</div>';return;}
  function renderSVG(){
    const ser=allSer.filter(s=>!s.hidden);
    const W=cfg.w||620,H=cfg.h||245,L=62,R=14,Top=12,B=26;
    let lo=Infinity,hi=-Infinity;
    ser.forEach(s=>s.pts.forEach(p=>{if(p[1]<lo)lo=p[1];if(p[1]>hi)hi=p[1];}));
    (cfg.refLines||[]).forEach(rl=>{if(rl.val<lo)lo=rl.val;if(rl.val>hi)hi=rl.val;});
    if(!isFinite(lo)){lo=0;hi=1;}
    if(!cfg.freeY&&cfg.unit!=='×'&&cfg.unit!==''){if(lo>0)lo=0;if(hi<0)hi=0;}
    if(cfg.yMin!=null&&lo>cfg.yMin)lo=cfg.yMin;
    if(cfg.yMax!=null&&hi<cfg.yMax)hi=cfg.yMax;
    const n=nice(lo,hi);
    const spanX=(X1-X0)||1, spanY=(n.hi-n.lo)||1;
    const X=t=>L+(t-X0)/spanX*(W-L-R);
    const Y=v=>Top+(n.hi-v)/spanY*(H-Top-B);
    let s=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${escH(cfg.title||'')}">`;
    for(let v=n.lo;v<=n.hi+n.step*1e-4;v+=n.step){
      s+=`<line x1="${L}" x2="${W-R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" class="${Math.abs(v)<1e-9?'zl':'gl'}"/>`;
      s+=`<text x="${L-6}" y="${(Y(v)+3.5).toFixed(1)}" class="ax" text-anchor="end">${fx(v)}</text>`;
    }
    const yStep=X1-X0>14?2:1;
    for(let y=X0;y<=X1;y+=yStep)s+=`<text x="${X(y).toFixed(1)}" y="${H-6}" class="ax" text-anchor="middle">${y}</text>`;
    if(cfg.unit==='×')s+=`<line x1="${L}" x2="${W-R}" y1="${Y(1).toFixed(1)}" y2="${Y(1).toFixed(1)}" class="cut"/>`;
    (cfg.refLines||[]).forEach(rl=>{
      const yy=Y(rl.val).toFixed(1), rcol=`var(${rl.col||'--bad'})`;
      s+=`<line x1="${L}" x2="${W-R}" y1="${yy}" y2="${yy}" stroke="${rcol}" stroke-width="1.3" stroke-dasharray="5 4" opacity=".85"/>`;
      if(rl.label)s+=`<text x="${W-R-4}" y="${(Y(rl.val)-4).toFixed(1)}" class="ref-lbl" style="fill:${rcol}" text-anchor="end">${escH(rl.label)}</text>`;
    });
    ser.forEach(sr=>{
      const c=`var(${sr.col})`,pts=sr.pts;
      let st=1;for(let i=1;i<pts.length;i++){const d=pts[i][0]-pts[i-1][0];if(d>0&&d<st)st=d;}
      sr.step=st;
      let d='',prev=null;
      pts.forEach(p=>{
        d+=(prev!==null&&p[0]-prev<st*2.6?' L':' M')+X(p[0]).toFixed(1)+','+Y(p[1]).toFixed(1);
        prev=p[0];
      });
      s+=`<path class="ln" stroke="${c}" d="${d}"/>`;
      if(pts.length<=36)pts.forEach(p=>{s+=`<circle cx="${X(p[0]).toFixed(1)}" cy="${Y(p[1]).toFixed(1)}" r="2.8" fill="${c}" stroke="var(--card)" stroke-width="1"/>`;});
    });
    s+=`<line class="xl cut" y1="${Top}" y2="${H-B}" x1="-20" x2="-20" style="stroke-dasharray:none;opacity:.45"/></svg>`;
    const leg='<div class="leg">'+allSer.map((sr,i)=>`<span data-i="${i}" class="${sr.hidden?'off':''}"><i style="background:var(${sr.col})"></i>${escH(sr.name)}</span>`).join('')+'</div>';
    el.innerHTML=s+leg;
    el.querySelectorAll('.leg span').forEach(sp=>{
      sp.addEventListener('click',()=>{allSer[+sp.dataset.i].hidden=!allSer[+sp.dataset.i].hidden;renderSVG();});
    });
    const svg=el.querySelector('svg');
    const tip=document.createElement('div');tip.className='tip';tip.hidden=true;el.appendChild(tip);
    svg.addEventListener('mousemove',e=>{
      const r=svg.getBoundingClientRect();
      const t=X0+((e.clientX-r.left)/r.width*W-L)/(W-L-R)*spanX;
      if(t<X0||t>X1){tip.hidden=true;return;}
      const xl=svg.querySelector('.xl');
      const rows=ser.map(sr=>{
        const p=sr.pts.reduce((a,b)=>Math.abs(b[0]-t)<Math.abs(a[0]-t)?b:a);
        if(Math.abs(p[0]-t)>Math.max(0.12,(sr.step||0.1)*0.7))return '';
        return `<span style="color:var(${sr.col})">■</span> ${escH(sr.name)}: <b>${fx(p[1])}</b>`;
      }).filter(Boolean);
      xl.setAttribute('x1',X(t));xl.setAttribute('x2',X(t));
      if(!rows.length){tip.hidden=true;return;}
      const yr=Math.floor(t),mo=Math.min(12,Math.max(1,Math.floor((t-yr)*12)+1));
      tip.innerHTML=`${String(mo).padStart(2,'0')}.${yr}`+(cfg.unit?` · ${escH(cfg.unit)}`:'')+'<br>'+rows.join('<br>');
      tip.hidden=false;
      tip.style.left=Math.max(4,Math.min(e.clientX-r.left+12,r.width-tip.offsetWidth-4))+'px';
      tip.style.top='8px';
    });
    svg.addEventListener('mouseleave',()=>{tip.hidden=true;});
  }
  renderSVG();
}

// --- Country Selector ---
function initCountrySelector(){
  const inp=document.getElementById('ctySearch');
  const dd=document.getElementById('ctyDD');
  const chips=document.getElementById('quickChips');
  const allItems=[{id:'WORLD',label:'Мир (все страны)',tag:'WORLD',gdp:Infinity}].concat(
    DATA.countries.map(c=>({id:c,label:c,tag:DATA.tags[c]||'',gdp:(DATA.end[c]&&DATA.end[c].gdp)||0}))
  );
  function renderDD(q){
    const ql=(q||'').trim().toLowerCase();
    const list=allItems.filter(it=>!ql||it.label.toLowerCase().includes(ql)||it.tag.toLowerCase().includes(ql)).slice(0,60);
    dd.innerHTML=list.map(it=>`<div data-id="${escH(it.id)}" class="${it.id===CUR?'act':''}"><span>${escH(it.label)}</span><span class="tg">${escH(it.tag)}</span></div>`).join('')||'<div class="empty">Не найдено</div>';
    dd.querySelectorAll('div[data-id]').forEach(el=>el.addEventListener('mousedown',e=>{
      e.preventDefault();selectCountry(el.dataset.id);dd.classList.remove('open');
    }));
  }
  inp.addEventListener('focus',()=>{inp.select();renderDD('');dd.classList.add('open');});
  inp.addEventListener('input',()=>{renderDD(inp.value);dd.classList.add('open');});
  inp.addEventListener('blur',()=>setTimeout(()=>dd.classList.remove('open'),150));

  // Quick chips: WORLD + top-8 majors by GDP + player country (SWI)
  const tagMap={};
  DATA.countries.forEach(c=>{const t=DATA.tags[c];if(t&&!tagMap[t])tagMap[t]=c;});
  const qlist=[{id:'WORLD',lbl:'Мир'}];
  DATA.countries.slice(0,8).forEach(c=>{qlist.push({id:c,lbl:DATA.tags[c]||c.slice(0,8)});});
  const swi=tagMap['SWI'];
  if(swi&&!qlist.some(x=>x.id===swi))qlist.push({id:swi,lbl:'SWI ★'});
  chips.innerHTML=qlist.map(q=>`<button type="button" class="chip" data-id="${escH(q.id)}" aria-pressed="${q.id===CUR}">${escH(q.lbl)}</button>`).join('');
  chips.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>selectCountry(b.dataset.id)));
}

function wireExpandables(root){
  (root||document).querySelectorAll('button.more-btn').forEach(btn=>{
    if(btn.dataset.wired)return;
    btn.dataset.wired='1';
    btn.addEventListener('click',()=>{
      const tb=btn.previousElementSibling.querySelector('tbody');
      const expanded=btn.dataset.open==='1';
      tb.querySelectorAll('tr.xrow').forEach(tr=>{tr.hidden=expanded;});
      btn.dataset.open=expanded?'0':'1';
      btn.textContent=expanded?`Показать все (${btn.dataset.tot})`:'Свернуть до топ-15';
    });
  });
}

function selectCountry(id){
  CUR=id;
  const inp=document.getElementById('ctySearch');
  inp.value=id==='WORLD'?'Мир (все страны)':(DATA.tags[id]?`${DATA.tags[id]} — ${id}`:id);
  document.querySelectorAll('#quickChips button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.id===id));
  renderAllDynamic();
}

// --- Dynamic Renderers ---
function getScopeLabel(){return CUR==='WORLD'?'Мир':(DATA.tags[CUR]?`${CUR} (${DATA.tags[CUR]})`:CUR);}

function renderDiagBanner(){
  const box=document.getElementById('driftCountry');
  if(!box)return;
  if(CUR==='WORLD'){
    const dl=DATA.mkt_world?DATA.mkt_world[0]:null;
    const gdp=lastVal(DATA.S['a.gdp'])||lastVal(DATA.S['w.gdp']);
    const m2=lastVal(DATA.S['w.m2'])||lastVal(DATA.S['a.m2']);
    box.innerHTML=dl!=null?`Мир: <b>${fm(dl)}</b>`+(gdp?` (${fpct(dl/gdp,2)} ВВП`:'')+(m2?`, ${fpct(dl/m2,2)} M2)`:')'):'Нет данных leak_cum в этом логе';
  }else{
    const e=DATA.end[CUR]||{};
    const dl=e._d_leak;
    const gdp=e.gdp, m2=e.m2;
    box.innerHTML=dl!=null?`${escH(CUR)}: <b>${fm(dl)}</b>`+(gdp?` (${fpct(dl/gdp,2)} ВВП`:'')+(m2?`, ${fpct(dl/m2,2)} M2)`:')'):`${escH(CUR)}: нет данных leak_cum`;
  }
}

function sumArr(arr){
  if(!arr)return 0;
  let s=0;for(let i=0;i<arr.length;i++)if(arr[i]!=null&&isFinite(arr[i]))s+=arr[i];
  return s;
}

function renderSubjects(){
  const lbl=getScopeLabel();
  const subjNames={all:'Обзор (все субъекты)',pops:'Население (по классам)',companies:'Компании',banks:'Банки и филиалы',funds:'Фонды',treasury:'Казна и ЦБ'};
  document.getElementById('subjTitle').textContent=`Экономика и субъекты: ${subjNames[CUR_SUBJ]||'Обзор'} — ${lbl}`;
  const kpiEl=document.getElementById('subjKpis');
  const chartsEl=document.getElementById('subjCharts');
  const S=DATA.S, M=1e-6;
  const isW=(CUR==='WORLD');
  const cc=isW?{}:(DATA.C[CUR]||{});
  const e=isW?{}:(DATA.end[CUR]||{});

  function setKpis(items){
    kpiEl.innerHTML=items.map(k=>`<div class="kpi"><div class="kl">${k[0]}</div><div class="kv">${k[1]}</div><div class="ks">${k[2]||''}</div></div>`).join('');
  }

  if(CUR_SUBJ==='all'){
    chartsEl.innerHTML=`
      <div class="grid2">
        <div class="card"><h3>Казна, ВВП и госдолг</h3><div id="ch_subj_macro" class="chart"></div></div>
        <div class="card"><h3>Коммерческие банки и ЦБ</h3><div id="ch_subj_banks" class="chart"></div></div>
      </div>
      <div class="grid2">
        <div class="card"><h3>Население и компании</h3><div id="ch_subj_pops" class="chart"></div></div>
        <div class="card"><h3>Инвестиционные фонды (EFU)</h3><div id="ch_subj_funds" class="chart"></div></div>
      </div>`;
    if(isW){
      const gdp=lastVal(S['a.gdp'])||lastVal(S['w.gdp']);
      const tr=lastVal(S['w.treasury'])||lastVal(S['a.treasury']);
      const debt=lastVal(S['a.debt']);
      const pool=lastVal(S['w.pool'])||lastVal(S['a.pool']);
      const bkcap=lastVal(S['w.bkcap'])||lastVal(S['a.bkcap']);
      const dep=lastVal(S['w.deposits'])||lastVal(S['a.deposits']);
      const loans=lastVal(S['w.loans'])||lastVal(S['a.loans']);
      const sav=lastVal(S['a.savings']);
      const popm=lastVal(S['a.popm']);
      const fdeq=lastVal(S['fd.equity'])||lastVal(S['fd.capital']);
      setKpis([
        ['ВВП мира',fm(gdp),'последний месяц'],
        ['Казна / Госдолг',fm(tr)+' / '+fm(debt),gdp?fpct((debt||0)/gdp)+' ВВП':''],
        ['Пул / Капитал банков',fm(pool)+' / '+fm(bkcap),''],
        ['Вклады / Кредиты',fm(dep)+' / '+fm(loans),''],
        ['Сбережения / Кубышка',fm(sav)+' / '+fm(popm),'население'],
        ['Фонды (капитал)',fm(fdeq),'биржевые фонды'],
      ]);
      drawChart('ch_subj_macro',{title:'ВВП, казна и долг мира, млн',unit:'млн',series:[
        ['ВВП',ptsFrom(S['a.gdp']||S['w.gdp'],M)],['Казна',ptsFrom(S['w.treasury']||S['a.treasury'],M)],
        ['Госдолг',ptsFrom(S['a.debt'],M)],['Облигации у держ.',ptsFrom(S['a.bonds_abroad'],M)]
      ]});
      drawChart('ch_subj_banks',{title:'Банки и ЦБ мира, млн',unit:'млн',series:[
        ['Вклады',ptsFrom(S['w.deposits']||S['a.deposits'],M)],['Кредиты',ptsFrom(S['w.loans']||S['a.loans'],M)],
        ['Капитал банков',ptsFrom(S['w.bkcap']||S['a.bkcap'],M)],['Пул',ptsFrom(S['w.pool']||S['a.pool'],M)],
        ['Долг банков ЦБ',ptsFrom(S['w.cbdebt'],M)],['Резерв ЦБ',ptsFrom(S['a.cbm'],M)]
      ]});
      drawChart('ch_subj_pops',{title:'Население и компании мира, млн',unit:'млн',series:[
        ['Сбережения нас.',ptsFrom(S['a.savings'],M)],['Вклады нас.',ptsFrom(S['a.deposits'],M)],
        ['Кубышка нас.',ptsFrom(S['a.popm'],M)],['Вклады компаний',ptsFrom(S['a.comp_dep'],M)]
      ]});
      drawChart('ch_subj_funds',{title:'Инвестиционные фонды мира, млн',unit:'млн',series:[
        ['Активы (spread+value)',ptsFrom(S['fd.assets'],M)],['Капитал (equity)',ptsFrom(S['fd.equity'],M)],
        ['Долг фондов',ptsFrom(S['fd.debt'],M)],['Вклад дилера',ptsFrom(S['fd.dep'],M)],
        ['Капитал дилера',ptsFrom(S['fd.capital'],M)]
      ]});
    }else{
      setKpis([
        ['ВВП',fm(e.gdp),e._gdp0?`старт ${fm(e._gdp0)}`:''],
        ['Казна / Госдолг',fm(e.treasury)+' / '+fm(e.debt),e.gdp?fpct((e.debt||0)/e.gdp)+' ВВП':''],
        ['Доход / Расход нед.',fm(e.inc)+' / '+fm(e.exp),'бюджет'],
        ['Пул / Капитал банков',fm(e.pool)+' / '+fm(e.bkcap),''],
        ['Вклады / Кредиты',fm(e.deposits)+' / '+fm(e.loans),''],
        ['Сбережения / Кубышка',fm(e.savings)+' / '+fm(e.popm),'население'],
      ]);
      drawChart('ch_subj_macro',{title:`ВВП, казна и долг — ${CUR}, млн`,unit:'млн',series:[
        ['ВВП',ptsFrom(cc.gdp,M)],['Казна',ptsFrom(cc.treasury,M)],
        ['Госдолг',ptsFrom(cc.debt,M)],['Предел кредита',ptsFrom(cc.credit,M)],
        ['Облигации у держ.',ptsFrom(cc.bonds_abroad,M)]
      ]});
      drawChart('ch_subj_banks',{title:`Банки и ЦБ — ${CUR}, млн`,unit:'млн',series:[
        ['Вклады',ptsFrom(cc.deposits,M)],['Кредиты',ptsFrom(cc.loans,M)],
        ['Капитал банков',ptsFrom(cc.bkcap,M)],['Пул',ptsFrom(cc.pool,M)],
        ['Долг ЦБ',ptsFrom(cc.cbdebt,M)],['Резерв ЦБ',ptsFrom(cc.cbm,M)]
      ]});
      drawChart('ch_subj_pops',{title:`Население и компании — ${CUR}, млн`,unit:'млн',series:[
        ['Сбережения нас.',ptsFrom(cc.savings,M)],['Вклады нас.',ptsFrom(cc.deposits,M)],
        ['Кубышка нас.',ptsFrom(cc.popm,M)],['Вклады компаний',ptsFrom(cc.comp_dep,M)],
        ['Касса бизнеса',ptsFrom(cc.bcash,M)]
      ]});
      const fd=cc._fd||{};
      drawChart('ch_subj_funds',{title:`Инвестиционные фонды — ${CUR}, тыс.`,unit:'тыс.',series:[
        ['Активы',ptsFrom(fd.assets,1e-3)],['Капитал (equity)',ptsFrom(fd.equity,1e-3)],
        ['Долг',ptsFrom(fd.debt,1e-3)],['Вклад дилера',ptsFrom(fd.dep,1e-3)],
        ['PnL',ptsFrom(fd.pnl,1e-3)],['Арбитраж (зол.)',ptsFrom(fd.arb,1e-3)]
      ]});
    }
    renderBooksTable(CUR,'all');
  }else if(CUR_SUBJ==='pops'){
    chartsEl.innerHTML=`
      <div class="grid2">
        <div class="card"><h3>Сбережения, вклады, кубышка (металл) и наличные</h3><div id="ch_sp_sav" class="chart"></div></div>
        <div class="card"><h3>Доверие, радикалы, лоялисты и доля металла</h3><div id="ch_sp_soc" class="chart"></div></div>
      </div>
      <div class="card"><h3>Потери держателей по классам (EFJ|hold_loss: верхний / средний / нижний / крестьяне)</h3><div id="ch_sp_hl" class="chart"></div></div>`;
    const hlU=isW?S['hl.u']:cc.hl_u, hlM=isW?S['hl.m']:cc.hl_m, hlL=isW?S['hl.l']:cc.hl_l, hlP=isW?S['hl.p']:cc.hl_p;
    if(isW){
      const sav=lastVal(S['a.savings']), dep=lastVal(S['a.deposits']), popm=lastVal(S['a.popm']), m0=lastVal(S['w.m0']);
      setKpis([
        ['Сбережения мира',fm(sav),'наличные + вклады'],
        ['Вклады населения',fm(dep),sav?fpct((dep||0)/sav)+' сбер.':''],
        ['Кубышка (металл)',fm(popm),'физический металл'],
        ['Наличные (M0)',fm(m0),'банкноты на руках'],
        ['Потери классов (u/m/l)',fm(sumArr(hlU)+sumArr(hlM)+sumArr(hlL)),'за весь прогон'],
      ]);
      drawChart('ch_sp_sav',{title:'Население мира: сбережения, вклады, кубышка, наличные, млн',unit:'млн',series:[
        ['Сбережения',ptsFrom(S['a.savings'],M)],['Вклады',ptsFrom(S['a.deposits'],M)],
        ['Кубышка (металл)',ptsFrom(S['a.popm'],M)],['Наличные (M0)',ptsFrom(S['w.m0'],M)]
      ]});
      drawChart('ch_sp_soc',{title:'Доля радикалов в крупнейших странах, %',unit:'%',series:
        DATA.big.slice(0,6).map(c=>[c,ptsFrom((DATA.C[c]||{}).radical,100)])
      });
    }else{
      const m0arr=cc.m0||cc.m0_est;
      setKpis([
        ['Сбережения',fm(e.savings),'население'],
        ['Вклады',fm(e.deposits),e.savings?fpct((e.deposits||0)/e.savings)+' сбер.':''],
        ['Кубышка (металл)',fm(e.popm),e.popm_share!=null?`доля ${fpct(e.popm_share)} (цель ${fpct(e.popm_target)})`:''],
        ['Наличные (M0)',fm(lastVal(m0arr)),e.cash_want!=null?`цель ${fm(e.cash_want)}`:''],
        ['Доверие / Паника',e.trust!=null?fx(e.trust):'—',e.panic>0?'ПАНИКА':'спокойно'],
        ['Радикалы / Лоялисты',`${fpct(e.radical)} / ${fpct(e.loyalist)}`,e.sol!=null?`SoL ${fx(e.sol)} · грам. ${fpct(e.literacy)}`:''],
      ]);
      drawChart('ch_sp_sav',{title:`Население — ${CUR}: сбережения, вклады, кубышка, наличные, млн`,unit:'млн',series:[
        ['Сбережения',ptsFrom(cc.savings,M)],['Вклады',ptsFrom(cc.deposits,M)],
        ['Кубышка (металл)',ptsFrom(cc.popm,M)],['Наличные (M0)',ptsFrom(m0arr,M)],
        ['Цель наличных',ptsFrom(cc.cash_want,M)]
      ]});
      drawChart('ch_sp_soc',{title:`Доверие, радикалы, лоялисты и кубышка — ${CUR}, %`,unit:'%',series:[
        ['Доверие (×100)',ptsFrom(cc.trust,100)],['Радикалы %',ptsFrom(cc.radical,100)],
        ['Лоялисты %',ptsFrom(cc.loyalist,100)],['Доля металла %',ptsFrom(cc.popm_share,100)],
        ['Цель металла %',ptsFrom(cc.popm_target,100)]
      ]});
    }
    const hlSer=[
      ['Верхний класс (u)',ptsFrom(hlU,1e-3)],['Средний класс (m)',ptsFrom(hlM,1e-3)],
      ['Нижний класс (l)',ptsFrom(hlL,1e-3)]
    ];
    if(hlP&&hlP.some(v=>v))hlSer.push(['Крестьяне (p)',ptsFrom(hlP,1e-3)]);
    drawChart('ch_sp_hl',{title:`Потери держателей по классам — ${lbl}, тыс.`,unit:'тыс.',series:hlSer});
    const el=document.getElementById('subjTables');
    const hasP=!!(hlP&&hlP.some(v=>v));
    el.innerHTML=`<h3>Разбивка населения по классам (задел под 4 страты)</h3>
      <p class="lead">Сейчас <code>EFJ|hold_loss</code> логирует 3 страты (верхний <code>u</code>, средний <code>m</code>, нижний <code>l</code>); 4-я строка «Крестьяне (<code>p</code>)» автоматически подхватится после выделения крестьян в логе.</p>
      <div class="tw"><table><thead><tr><th>Класс населения</th><th>Код в логе</th><th class="n">Суммарные потери за прогон</th><th class="n">Последний месяц</th><th>Статус</th></tr></thead><tbody>
        <tr><td>Верхний класс (капиталисты, аристократы)</td><td><code>u</code></td><td class="n">${fm(sumArr(hlU))}</td><td class="n">${fm(lastVal(hlU))}</td><td><span class="badge b-ok">Активно</span></td></tr>
        <tr><td>Средний класс (инженеры, лавочники, офицеры)</td><td><code>m</code></td><td class="n">${fm(sumArr(hlM))}</td><td class="n">${fm(lastVal(hlM))}</td><td><span class="badge b-ok">Активно</span></td></tr>
        <tr><td>Нижний класс (рабочие, служащие)</td><td><code>l</code></td><td class="n">${fm(sumArr(hlL))}</td><td class="n">${fm(lastVal(hlL))}</td><td><span class="badge b-ok">Активно</span></td></tr>
        <tr><td>Крестьяне (подсобные хозяйства)</td><td><code>p</code></td><td class="n">${hasP?fm(sumArr(hlP)):'0'}</td><td class="n">${hasP?fm(lastVal(hlP)):'—'}</td><td><span class="badge ${hasP?'b-ok':'b-info'}">${hasP?'Активно':'Задел под 4-й класс'}</span></td></tr>
      </tbody></table></div>`;
  }else if(CUR_SUBJ==='companies'){
    chartsEl.innerHTML=`
      <div class="grid2">
        <div class="card"><h3>Касса бизнеса и вклады компаний</h3><div id="ch_sc_cash" class="chart"></div></div>
        <div class="card"><h3>Уровни зданий (частные vs гос.) и дистресс компаний</h3><div id="ch_sc_lvl" class="chart"></div></div>
      </div>`;
    const cosAll=isW
      ?Object.entries(DATA.co_top).flatMap(([ctyName,arr])=>arr.map(x=>Object.assign({_cty:ctyName},x))).sort((a,b)=>(b.acc||0)-(a.acc||0)).slice(0,40)
      :(DATA.co_top[CUR]||[]);
    const totAcc=cosAll.reduce((s,c)=>s+(c.acc||0),0), totDebt=cosAll.reduce((s,c)=>s+(c.debt||0),0);
    const totDiv=cosAll.reduce((s,c)=>s+(c.div||0),0), totDist=cosAll.filter(c=>(c.distress||0)>0).length;
    setKpis([
      ['Вклады компаний',fm(isW?lastVal(S['a.comp_dep']):e.comp_dep),'счета компаний в пуле'],
      ['Касса бизнеса',fm(isW?lastVal(S['w.bcash']):lastVal(cc.bcash)),'небанковские здания'],
      ['Счета / Долг (топ EFJ|comp)',`${fm(totAcc)} / ${fm(totDebt)}`,`${cosAll.length} компаний в списке`],
      ['Дивиденды / Дистресс',`${fm(totDiv)} / ${totDist}`,totDist>0?'есть компании в дистрессе':'без дистресса'],
    ]);
    if(isW){
      drawChart('ch_sc_cash',{title:'Мир: касса бизнеса и вклады компаний, млн',unit:'млн',series:[
        ['Касса бизнеса',ptsFrom(S['w.bcash'],M)],['Вклады компаний',ptsFrom(S['a.comp_dep'],M)]
      ]});
      drawChart('ch_sc_lvl',{title:'Мир: выкуп уровней из пула и казны, млн',unit:'млн',series:[
        ['Выкуп из пула (l.pool)',ptsFrom(S['l.pool'],M)],['Выкуп казной (l.tr)',ptsFrom(S['l.tr'],M)]
      ]});
    }else{
      drawChart('ch_sc_cash',{title:`${CUR}: касса бизнеса и вклады компаний, млн`,unit:'млн',series:[
        ['Касса бизнеса (EFW|acc)',ptsFrom(cc.bcash,M)],['Вклады компаний (comp_dep)',ptsFrom(cc.comp_dep,M)]
      ]});
      drawChart('ch_sc_lvl',{title:`${CUR}: частные и гос. уровни, дистресс компаний`,unit:'',series:[
        ['Частные уровни (privlv)',ptsFrom(cc.privlv,1)],['Гос. уровни (govlv)',ptsFrom(cc.govlv,1)],
        ['Компании в дистрессе',ptsFrom(cc.co_distress,1)]
      ]});
    }
    renderBooksTable(CUR,'companies');
  }else if(CUR_SUBJ==='banks'){
    chartsEl.innerHTML=`
      <div class="grid2">
        <div class="card"><h3>Баланс банков (вклады, кредиты, капитал, пул, долг ЦБ)</h3><div id="ch_sb_bal" class="chart"></div></div>
        <div class="card"><h3>Ставки банков по типам (депозит / кредит / спред)</h3><div id="ch_sb_rates" class="chart"></div></div>
      </div>`;
    const brs=DATA.br_last.filter(r=>isW||r.host===CUR||r.parent===DATA.tags[CUR]);
    setKpis([
      ['Капитал банков',fm(isW?(lastVal(S['w.bkcap'])||lastVal(S['a.bkcap'])):e.bkcap),'собственный капитал'],
      ['Вклады / Кредиты',`${fm(isW?(lastVal(S['w.deposits'])||lastVal(S['a.deposits'])):e.deposits)} / ${fm(isW?(lastVal(S['w.loans'])||lastVal(S['a.loans'])):e.loans)}`,''],
      ['Инвестпул',fm(isW?(lastVal(S['w.pool'])||lastVal(S['a.pool'])):e.pool),'ликвидность'],
      ['Долг банков ЦБ',fm(isW?lastVal(S['w.cbdebt']):lastVal(cc.cbdebt)),'рефинансирование'],
      ['Иностр. филиалы',String(brs.length),'записей EFK|branch_month'],
    ]);
    if(isW){
      drawChart('ch_sb_bal',{title:'Банки мира: вклады, кредиты, капитал, пул, долг ЦБ, млн',unit:'млн',series:[
        ['Вклады',ptsFrom(S['w.deposits']||S['a.deposits'],M)],['Кредиты',ptsFrom(S['w.loans']||S['a.loans'],M)],
        ['Капитал банков',ptsFrom(S['w.bkcap']||S['a.bkcap'],M)],['Пул',ptsFrom(S['w.pool']||S['a.pool'],M)],
        ['Долг ЦБ',ptsFrom(S['w.cbdebt'],M)]
      ]});
      drawChart('ch_sb_rates',{title:'Эффективная ставка по крупнейшим странам, %',unit:'%',series:
        DATA.big.slice(0,6).map(c=>[c,ptsFrom((DATA.C[c]||{}).grate,100)])
      });
    }else{
      drawChart('ch_sb_bal',{title:`Банки ${CUR}: баланс, млн`,unit:'млн',series:[
        ['Вклады',ptsFrom(cc.deposits,M)],['Кредиты',ptsFrom(cc.loans,M)],
        ['Капитал банков',ptsFrom(cc.bkcap,M)],['Пул',ptsFrom(cc.pool,M)],
        ['Долг ЦБ',ptsFrom(cc.cbdebt,M)]
      ]});
      const bk=cc._bk||{};
      const bser=[];
      Object.keys(bk).forEach(k=>{
        if(bk[k].rate)bser.push([`${k}: депозит`,ptsFrom(bk[k].rate,100)]);
        if(bk[k].lrate)bser.push([`${k}: кредит`,ptsFrom(bk[k].lrate,100)]);
        if(bk[k].rate&&bk[k].lrate)bser.push([`${k}: спред`,diffPts(bk[k].lrate,bk[k].rate,100)]);
      });
      drawChart('ch_sb_rates',{title:`Ставки банков по типам — ${CUR}, %`,unit:'%',series:bser});
    }
    renderBooksTable(CUR,'banks');
  }else if(CUR_SUBJ==='funds'){
    chartsEl.innerHTML=`
      <div class="grid2">
        <div class="card"><h3>Активы, капитал (equity) и долг фондов</h3><div id="ch_sf_bal" class="chart"></div></div>
        <div class="card"><h3>PnL, доходы/расходы и арбитраж фондов</h3><div id="ch_sf_pnl" class="chart"></div></div>
      </div>`;
    const fds=Object.entries(DATA.fd_last).filter(([c])=>isW||c===CUR);
    const fA=fds.reduce((s,[,f])=>s+(f.assets||0),0), fD=fds.reduce((s,[,f])=>s+(f.debt||0),0);
    const fE=fds.reduce((s,[,f])=>s+(f.equity!=null?f.equity:(f.capital||0)),0);
    const fU=fds.reduce((s,[,f])=>s+(f.units!=null?f.units:(f.shares||0)),0);
    const fP=fds.reduce((s,[,f])=>s+(f.pnl||0),0), fArb=fds.reduce((s,[,f])=>s+(f.arb||0),0);
    setKpis([
      ['Активы фондов',fm(fA),`${fds.length} фондов (EFU|dep)`],
      ['Капитал (equity)',fm(fE),fA?fpct(fE/fA)+' активов':''],
      ['Долг фондов',fm(fD),'заимствования'],
      ['Паи (units)',fm(fU),'в обращении'],
      ['PnL / Арбитраж (зол.)',`${fm(fP)} / ${fx(fArb)}`,'последний месяц'],
    ]);
    if(isW){
      drawChart('ch_sf_bal',{title:'Инвестиционные фонды мира: активы, капитал, долг, млн',unit:'млн',series:[
        ['Активы (spread+value)',ptsFrom(S['fd.assets'],M)],['Капитал (equity)',ptsFrom(S['fd.equity'],M)],
        ['Долг фондов',ptsFrom(S['fd.debt'],M)],['Вклад дилера',ptsFrom(S['fd.dep'],M)]
      ]});
      drawChart('ch_sf_pnl',{title:'Инвестиционные фонды мира: капитал дилера и PnL, млн',unit:'млн',series:[
        ['Капитал дилера',ptsFrom(S['fd.capital'],M)],['PnL',ptsFrom(S['fd.pnl'],M)],
        ['Арбитраж (зол., ×1000)',ptsFrom(S['fd.arb'],1e-3)]
      ]});
    }else{
      const fd=cc._fd||{};
      drawChart('ch_sf_bal',{title:`Инвестиционные фонды ${CUR}: баланс, тыс.`,unit:'тыс.',series:[
        ['Активы',ptsFrom(fd.assets,1e-3)],['Капитал (equity)',ptsFrom(fd.equity,1e-3)],
        ['Долг',ptsFrom(fd.debt,1e-3)],['Вклад дилера',ptsFrom(fd.dep,1e-3)]
      ]});
      drawChart('ch_sf_pnl',{title:`Инвестиционные фонды ${CUR}: доходы, расходы, PnL, арбитраж, тыс.`,unit:'тыс.',series:[
        ['Доход (inc)',ptsFrom(fd.inc,1e-3)],['Расход (exp)',ptsFrom(fd.exp,1e-3)],
        ['PnL',ptsFrom(fd.pnl,1e-3)],['Арбитраж (зол.)',ptsFrom(fd.arb,1e-3)]
      ]});
    }
    renderBooksTable(CUR,'funds');
  }else if(CUR_SUBJ==='treasury'){
    chartsEl.innerHTML=`
      <div class="grid2">
        <div class="card"><h3>Бюджет, казна, госдолг и облигации</h3><div id="ch_st_bud" class="chart"></div></div>
        <div class="card"><h3>ЦБ: погашаемые обязательства (liab_conv) vs доступный резерв (res_conv)</h3><div id="ch_st_cb" class="chart"></div></div>
      </div>`;
    if(isW){
      const gdp=lastVal(S['a.gdp'])||lastVal(S['w.gdp']);
      const tr=lastVal(S['w.treasury'])||lastVal(S['a.treasury']), debt=lastVal(S['a.debt']);
      const lc=lastVal(S['a.liab_conv']), rc=lastVal(S['a.res_conv']), cbm=lastVal(S['a.cbm']);
      setKpis([
        ['Казна мира',fm(tr),''],
        ['Госдолг мира',fm(debt),gdp?fpct((debt||0)/gdp)+' ВВП':''],
        ['Доходы / Расходы нед.',`${fm(lastVal(S['a.inc']))} / ${fm(lastVal(S['a.exp']))}`,'сумма по странам'],
        ['Резерв ЦБ (cbm)',fm(cbm),'металл и девизы'],
        ['liab_conv / res_conv',`${fm(lc)} / ${fm(rc)}`,lc?`покрытие ${fpct((rc||0)/lc)}`:''],
      ]);
      drawChart('ch_st_bud',{title:'Мир: ВВП, казна, госдолг, доходы и расходы, млн',unit:'млн',series:[
        ['Казна',ptsFrom(S['w.treasury']||S['a.treasury'],M)],['Госдолг',ptsFrom(S['a.debt'],M)],
        ['Облигации у держ.',ptsFrom(S['a.bonds_abroad'],M)],['Доходы нед.',ptsFrom(S['a.inc'],M)],
        ['Расходы нед.',ptsFrom(S['a.exp'],M)]
      ]});
      drawChart('ch_st_cb',{title:'Мир: погашаемые обязательства (liab_conv) vs резерв (res_conv), млн',unit:'млн',series:[
        ['Обязательства (liab_conv)',ptsFrom(S['a.liab_conv'],M)],
        ['Доступный резерв (res_conv)',ptsFrom(S['a.res_conv'],M)],
        ['Резерв ЦБ (cbm)',ptsFrom(S['a.cbm'],M)],['Кубышки казны (trm)',ptsFrom(S['a.trm'],M)]
      ]});
    }else{
      const std=DATA.std_labels[Math.round(e.std!=null?e.std:0)]||'—';
      const rsrc=DATA.rate_src_labels[Math.round(e.rate_src||0)]||'—';
      setKpis([
        ['Казна / Госдолг',`${fm(e.treasury)} / ${fm(e.debt)}`,e.gdp?fpct((e.debt||0)/e.gdp)+' ВВП':''],
        ['Доходы / Расходы нед.',`${fm(e.inc)} / ${fm(e.exp)}`,'бюджет'],
        ['Предел кредита / Облигации',`${fm(e.credit)} / ${fm(e.bonds_abroad)}`,''],
        ['Резерв ЦБ / Покрытие',`${fm(e.cbm)} / ${e.cover!=null?fx(e.cover):'—'}`,std],
        ['liab_conv / res_conv',`${fm(e.liab_conv)} / ${fm(e.res_conv)}`,rsrc],
      ]);
      drawChart('ch_st_bud',{title:`Казна и бюджет ${CUR}, млн`,unit:'млн',series:[
        ['Казна',ptsFrom(cc.treasury,M)],['Госдолг',ptsFrom(cc.debt,M)],
        ['Предел кредита',ptsFrom(cc.credit,M)],['Облигации у держ.',ptsFrom(cc.bonds_abroad,M)],
        ['Доходы нед.',ptsFrom(cc.inc,M)],['Расходы нед.',ptsFrom(cc.exp,M)]
      ]});
      drawChart('ch_st_cb',{title:`ЦБ и эмиссия ${CUR}: liab_conv vs res_conv, млн`,unit:'млн',series:[
        ['Обязательства (liab_conv)',ptsFrom(cc.liab_conv,M)],
        ['Доступный резерв (res_conv)',ptsFrom(cc.res_conv,M)],
        ['Резерв ЦБ (cbm)',ptsFrom(cc.cbm,M)],['Наличные (M0)',ptsFrom(cc.m0||cc.m0_est,M)]
      ]});
    }
    const el=document.getElementById('subjTables');
    el.innerHTML=`<div class="empty" style="padding:10px">Детализация ставок ЦБ, стандарта и курса — на вкладке <b>5. Ставки и инфляция</b>; валовые потоки <code>EFF|</code> (банкноты, облигации, золото) — на вкладке <b>4. Активы и потоки</b>.</div>`;
  }
}

function renderBooksTable(scope,mode='all'){
  const el=document.getElementById('subjTables');
  let html='';
  const showBanks=(mode==='all'||mode==='banks');
  const showComp=(mode==='all'||mode==='companies');
  const showFunds=(mode==='all'||mode==='funds');

  if(showBanks&&scope!=='WORLD'){
    const books=DATA.bk_last[scope]||[];
    if(books.length){
      html+='<h3>Книги банков (последний месяц, EFJ|bank_book)</h3><div class="tw"><table><thead><tr><th>Тип</th><th class="n">Уровни</th><th class="n">Капитал</th><th class="n">Вклады</th><th class="n">Потреб. кр.</th><th class="n">Дел. кр.</th><th class="n">Долг ЦБ</th><th class="n">Облигации</th><th class="n">Касса</th><th class="n">Доход мес.</th><th class="n">Расход</th><th class="n">Списания</th><th class="n">Ставка вкл./кр.</th></tr></thead><tbody>';
      books.forEach(b=>{
        html+=`<tr><td><code>${escH(b.kind)}</code></td><td class="n">${fx(b.levels)}</td><td class="n">${fm(b.cap)}</td><td class="n">${fm(b.dep)}</td><td class="n">${fm(b.cc)}</td><td class="n">${fm(b.bc)}</td><td class="n">${fm(b.cbd)}</td><td class="n">${fm(b.bonds)}</td><td class="n">${fm(b.cash)}</td><td class="n">${fm(b.inc_month!=null?b.inc_month:b.inc)}</td><td class="n">${fm(b.exp)}</td><td class="n">${fm(b.woff)}</td><td class="n">${fpct(b.rate,2)} / ${fpct(b.lrate,2)}</td></tr>`;
      });
      html+='</tbody></table></div>';
    }
  }
  if(showComp){
    const cos=scope==='WORLD'
      ?Object.entries(DATA.co_top).flatMap(([ctyName,arr])=>arr.map(x=>Object.assign({_cty:ctyName},x))).sort((a,b)=>(b.acc||0)-(a.acc||0)).slice(0,40)
      :(DATA.co_top[scope]||[]);
    if(cos.length){
      const hdrCty=scope==='WORLD'?'<th>Страна</th>':'';
      html+=`<h3 style="margin-top:14px">Крупнейшие компании (EFJ|comp)</h3><div class="tw"><table><thead><tr>${hdrCty}<th>Компания</th><th class="n">Уровни</th><th class="n">Счёт (acc)</th><th class="n">Касса</th><th class="n">Долг</th><th class="n">Приток</th><th class="n">Отток</th><th class="n">Дивиденды</th><th class="n">Дистресс</th></tr></thead><tbody>`;
      cos.forEach((c,i)=>{
        const tdCty=scope==='WORLD'?`<td>${escH(c._cty)}</td>`:'';
        html+=`<tr${i>=15?' class="xrow" hidden':''}>${tdCty}<td>${escH(c.name)}</td><td class="n">${fx(c.levels)}</td><td class="n">${fm(c.acc)}</td><td class="n">${fm(c.cash)}</td><td class="n">${fm(c.debt)}</td><td class="n">${fm(c.in)}</td><td class="n">${fm(c.out)}</td><td class="n">${fm(c.div)}</td><td class="n">${c.distress>0?'<span class="badge b-bad">'+fx(c.distress)+'</span>':'0'}</td></tr>`;
      });
      html+='</tbody></table></div>'+(cos.length>15?`<button type="button" class="more-btn" data-tot="${cos.length}">Показать все (${cos.length})</button>`:'');
    }
  }
  if(showBanks){
    const brs=DATA.br_last.filter(r=>scope==='WORLD'||r.host===scope||r.parent===DATA.tags[scope]);
    if(brs.length){
      html+='<h3 style="margin-top:14px">Иностранные филиалы банков (EFK|branch_month)</h3><div class="tw"><table><thead><tr><th>Страна пребывания</th><th>Головной (тег)</th><th>Тип</th><th>Компания</th><th class="n">Вклады</th><th class="n">Потреб. кр.</th><th class="n">Дел. кр.</th><th class="n">Капитал</th><th class="n">Приход (зол.)</th><th class="n">Выплата (зол.)</th></tr></thead><tbody>';
      brs.forEach((r,i)=>{
        html+=`<tr${i>=15?' class="xrow" hidden':''}><td>${escH(r.host)}</td><td><code>${escH(r.parent)}</code></td><td>${escH(r.parent_kind)}</td><td>${escH(r.company)}</td><td class="n">${fm(r.dep)}</td><td class="n">${fm(r.cc)}</td><td class="n">${fm(r.bc)}</td><td class="n">${fm(r.cap)}</td><td class="n">${fx(r.inc)}</td><td class="n">${fx(r.exp)}</td></tr>`;
      });
      html+='</tbody></table></div>'+(brs.length>15?`<button type="button" class="more-btn" data-tot="${brs.length}">Показать все (${brs.length})</button>`:'');
    }
  }
  if(showFunds){
    const fds=Object.entries(DATA.fd_last).filter(([c])=>scope==='WORLD'||c===scope);
    if(fds.length){
      html+='<h3 style="margin-top:14px">Инвестиционные фонды (EFU|dep)</h3><div class="tw"><table><thead><tr><th>Страна</th><th class="n">Активы</th><th class="n">Долг</th><th class="n">Капитал (equity)</th><th class="n">Паи (units)</th><th class="n">Доход</th><th class="n">Расход</th><th class="n">PnL</th><th class="n">Арбитраж (зол.)</th><th class="n">Вклад дилера</th></tr></thead><tbody>';
      fds.forEach(([c,f],i)=>{
        html+=`<tr${i>=15?' class="xrow" hidden':''}><td>${escH(c)}</td><td class="n">${fm(f.assets)}</td><td class="n">${fm(f.debt)}</td><td class="n">${fm(f.equity!=null?f.equity:f.capital)}</td><td class="n">${fm(f.units!=null?f.units:f.shares)}</td><td class="n">${fm(f.inc)}</td><td class="n">${fm(f.exp)}</td><td class="n">${fm(f.pnl)}</td><td class="n">${fx(f.arb)}</td><td class="n">${fm(f.dep)}</td></tr>`;
      });
      html+='</tbody></table></div>'+(fds.length>15?`<button type="button" class="more-btn" data-tot="${fds.length}">Показать все (${fds.length})</button>`:'');
    }
  }
  el.innerHTML=html||'<div class="empty">Для выбранного субъекта нет детализированных таблиц в этом прогоне.</div>';
  wireExpandables(el);
}

function renderMoney(){
  const lbl=getScopeLabel(), M=1e-6;
  document.getElementById('mTitle').textContent='Денежные агрегаты M0 / M1 / M2 / M3 — '+lbl;
  const kpiEl=document.getElementById('mKpis');
  if(CUR==='WORLD'){
    const S=DATA.S;
    const m0=lastVal(S['w.m0']), m1=lastVal(S['w.m1']), m2=lastVal(S['w.m2']), m3=lastVal(S['w.m3']), gdp=lastVal(S['a.gdp'])||lastVal(S['w.gdp']);
    kpiEl.innerHTML=[
      ['M0 (наличные)',fm(m0),m2?fpct(m0/m2)+' M2':''],
      ['M1',fm(m1),m2?fpct(m1/m2)+' M2':''],
      ['M2',fm(m2),gdp?fpct(m2/gdp)+' ВВП':''],
      ['M3',fm(m3),m2?`×${(m3/m2).toFixed(2)} к M2`:''],
    ].map(k=>`<div class="kpi"><div class="kl">${k[0]}</div><div class="kv">${k[1]}</div><div class="ks">${k[2]}</div></div>`).join('');
    drawChart('ch_m_agg',{title:'Денежная масса мира M0–M3, млн',unit:'млн',series:[
      ['M0',ptsFrom(S['w.m0'],M)],['M1',ptsFrom(S['w.m1'],M)],['M2',ptsFrom(S['w.m2'],M)],['M3',ptsFrom(S['w.m3'],M)]
    ]});
    drawChart('ch_m_struct',{title:'Структура денег мира: вклады, касса бизнеса, наличные, млн',unit:'млн',series:[
      ['Вклады',ptsFrom(S['w.deposits'],M)],['Касса бизнеса',ptsFrom(S['w.bcash'],M)],
      ['Наличные (M0)',ptsFrom(S['w.m0'],M)],['Пул банков',ptsFrom(S['w.pool'],M)]
    ]});
  }else{
    const cc=DATA.C[CUR]||{}, e=DATA.end[CUR]||{};
    const m0arr=cc.m0||cc.m0_est;
    const m0lbl=cc.m0?'M0':'M0 (оц. S−D)';
    const m0=lastVal(m0arr), m1=lastVal(cc.m1), m2=lastVal(cc.m2), m3=lastVal(cc.m3);
    kpiEl.innerHTML=[
      [m0lbl,fm(m0),m2&&m0!=null?fpct(m0/m2)+' M2':''],
      ['M1',fm(m1),cc.m1?'EFW|acc':'только у стран с acc-логом'],
      ['M2',fm(m2),e.gdp&&m2?fpct(m2/e.gdp)+' ВВП':''],
      ['M3',fm(m3),cc.m3?'EFW|acc':'только у стран с acc-логом'],
    ].map(k=>`<div class="kpi"><div class="kl">${k[0]}</div><div class="kv">${k[1]}</div><div class="ks">${k[2]}</div></div>`).join('');
    drawChart('ch_m_agg',{title:`M0 / M1 / M2 / M3 — ${CUR}, млн`,unit:'млн',series:[
      [m0lbl,ptsFrom(m0arr,M)],['M1',ptsFrom(cc.m1,M)],['M2',ptsFrom(cc.m2,M)],['M3',ptsFrom(cc.m3,M)]
    ]});
    drawChart('ch_m_struct',{title:`Компоненты M2 — ${CUR}, млн`,unit:'млн',series:[
      ['Вклады нас.',ptsFrom(cc.deposits,M)],['Вклады комп.',ptsFrom(cc.comp_dep,M)],
      ['Касса бизнеса',ptsFrom(cc.bcash,M)],[m0lbl,ptsFrom(m0arr,M)],['Цель наличных',ptsFrom(cc.cash_want,M)]
    ]});
  }
}

function renderAssets(){
  const lbl=getScopeLabel(), M=1e-6, S=DATA.S;
  const assetLbl=ASSET_LABELS[CUR_ASSET]||CUR_ASSET;
  document.getElementById('assetTitle').textContent=`Активы, валовые потоки EFF| и резервирование — ${lbl}`;

  // 1. Gross flows EFF| for selected asset (immediately under #assetPills!)
  const src=CUR==='WORLD'?DATA.eff_w:(DATA.eff_c[CUR]||{});
  // Update pill labels with direction counts for current scope
  document.querySelectorAll('#assetPills button').forEach(btn=>{
    const ak=btn.dataset.asset;
    const cnt=Object.keys(src[ak]||{}).length;
    btn.textContent=`${ASSET_SHORT[ak]||ak} (${cnt})`;
    btn.style.opacity=cnt>0?'1':'0.55';
    btn.classList.toggle('active',ak===CUR_ASSET);
  });

  const amap=src[CUR_ASSET]||{};
  const effNote=document.getElementById('effNote');
  const dkeys=Object.keys(amap);
  const isMetal=(CUR_ASSET==='gold'||CUR_ASSET==='silver');
  const h1=document.getElementById('effFlowsTitle');
  const h2=document.getElementById('effSecondTitle');
  if(h1)h1.textContent=`Валовые месячные потоки EFF|: ${assetLbl} — ${lbl}`;
  if(h2)h2.textContent=isMetal
    ?`Денежная оценка потоков EFF|: ${assetLbl} — ${lbl}`
    :`Накопленный итог потоков EFF|: ${assetLbl} — ${lbl}`;

  if(dkeys.length){
    const totVal=dkeys.reduce((acc,dk)=>acc+sumArr(amap[dk].v),0);
    effNote.innerHTML=`<span class="badge b-ok">EFF| валовые потоки</span> Актив <b>${escH(assetLbl)}</b> (${escH(lbl)}): направлений <b>${dkeys.length}</b>, суммарный валовый оборот <b>${fm(totVal)}</b> (без взаимогашения знаков).`;
    const ser=dkeys.map(dk=>[dk,ptsFrom(amap[dk].v,1)]);
    drawChart('ch_eff_flows',{title:`Валовые месячные потоки EFF|: ${assetLbl} (${lbl})`,unit:isMetal?'физ. ед.':'ден./паи',series:ser});
    if(isMetal){
      const mser=dkeys.filter(dk=>amap[dk].m).map(dk=>[dk+' (деньги)',ptsFrom(amap[dk].m,1e-3)]);
      drawChart('ch_eff_money',{title:`Денежная оценка потоков EFF|: ${assetLbl}, тыс.`,unit:'тыс.',series:mser.length?mser:dkeys.map(dk=>[dk+' (накопл.)',cumPts(amap[dk].v,1)])});
    }else{
      const cser=dkeys.map(dk=>[dk+' (накопл.)',cumPts(amap[dk].v,1)]);
      drawChart('ch_eff_money',{title:`Накопленный итог EFF|: ${assetLbl} (${lbl})`,unit:'ден./паи',series:cser});
    }
  }else{
    effNote.innerHTML=DATA.has_eff
      ?`<span class="badge b-info">EFF|</span> Нет ненулевых потоков по активу <b>${escH(assetLbl)}</b> для ${escH(lbl)}. Выберите актив со значением (&gt;0) на кнопках выше.`
      :`<span class="badge b-warn">Старый лог (до коммита 95791243)</span> Строки валовых потоков <code>EFF|</code> отсутствуют; показаны запасы и физический баланс металла.`;
    drawChart('ch_eff_flows',{title:`Валовые месячные потоки EFF|: ${assetLbl} (${lbl})`,unit:'',series:[]});
    drawChart('ch_eff_money',{title:`Накопленный итог / Денежная оценка EFF|: ${assetLbl} (${lbl})`,unit:'',series:[]});
  }

  // Interactive EFF| summary tables: selected asset directions + all-assets overview
  const tblEl=document.getElementById('effTableCard');
  if(tblEl){
    let html='';
    if(dkeys.length){
      html+=`<h3>Направления потоков EFF| — ${escH(assetLbl)} (${escH(lbl)})</h3><div class="tw"><table><thead><tr><th>Направление (откуда → куда)</th><th class="n">Сумма за прогон</th><th class="n">Среднее / мес.</th><th class="n">Последний мес.</th><th class="n">Пик</th>${isMetal?'<th class="n">Сумма (деньги)</th>':''}</tr></thead><tbody>`;
      dkeys.forEach(dk=>{
        const arr=(amap[dk].v||[]).filter(v=>v!=null&&isFinite(v));
        const tot=arr.reduce((a,b)=>a+b,0);
        const avg=arr.length?tot/arr.length:0;
        const lv=lastVal(amap[dk].v);
        const pk=arr.length?Math.max(...arr):0;
        const mtot=amap[dk].m?sumArr(amap[dk].m):null;
        html+=`<tr><td><code>${escH(dk)}</code></td><td class="n">${fm(tot)}</td><td class="n">${fm(avg)}</td><td class="n">${fm(lv)}</td><td class="n">${fm(pk)}</td>${isMetal?`<td class="n">${fm(mtot)}</td>`:''}</tr>`;
      });
      html+='</tbody></table></div>';
    }
    // All-assets overview table for current scope (clickable rows switch CUR_ASSET)
    html+=`<h3 style="margin-top:${dkeys.length?14:0}px">Сводка всех активов EFF| (${escH(lbl)}) — клик по строке переключает актив</h3><div class="tw"><table><thead><tr><th>Актив</th><th>Код</th><th class="n">Направлений</th><th class="n">Суммарный оборот</th><th class="n">Последний мес.</th><th class="n">Денежная оценка</th></tr></thead><tbody>`;
    ASSET_ORDER.forEach(ak=>{
      const m=src[ak]||{};
      const ks=Object.keys(m);
      const tot=ks.reduce((s,dk)=>s+sumArr(m[dk].v),0);
      const lv=ks.reduce((s,dk)=>s+(lastVal(m[dk].v)||0),0);
      const mt=ks.reduce((s,dk)=>s+(m[dk].m?sumArr(m[dk].m):0),0);
      const activeStyle=ak===CUR_ASSET?' style="background:rgba(59,130,246,0.12);font-weight:600;cursor:pointer"':' style="cursor:pointer"';
      html+=`<tr class="eff-row" data-asset="${escH(ak)}"${activeStyle}><td>${escH(ASSET_SHORT[ak]||ak)}</td><td><code>${escH(ak)}</code></td><td class="n">${ks.length}</td><td class="n">${ks.length?fm(tot):'—'}</td><td class="n">${ks.length?fm(lv):'—'}</td><td class="n">${mt?fm(mt):'—'}</td></tr>`;
    });
    html+='</tbody></table></div>';
    tblEl.innerHTML=html;
    tblEl.querySelectorAll('tr.eff-row').forEach(tr=>{
      tr.addEventListener('click',()=>{
        CUR_ASSET=tr.dataset.asset;
        renderAssets();
      });
    });
  }

  // 2. Issuer fractional reserve: liab_conv vs res_conv (SEPARATE from population hoard!)
  if(CUR==='WORLD'){
    drawChart('ch_reserve_conv',{title:'Мир: погашаемые обязательства эмитентов (liab_conv) vs доступный резерв (res_conv), млн',unit:'млн',series:[
      ['Погашаемые обязательства (liab_conv)',ptsFrom(S['a.liab_conv'],M)],
      ['Доступный резерв (res_conv)',ptsFrom(S['a.res_conv'],M)],
      ['Резерв ЦБ (cbm, fallback)',ptsFrom(S['a.cbm'],M)]
    ]});
    drawChart('ch_hoard_sep',{title:'Мир: кубышка населения (металл) vs цель кубышки, млн (отдельно от резерва ЦБ!)',unit:'млн',series:[
      ['Металл населения',ptsFrom(S['a.popm'],M)],['Цель кубышки',ptsFrom(S['a.target_money'],M)],
      ['Металл банков',ptsFrom(S['a.bankm'],M)],['Кубышки казны',ptsFrom(S['a.trm'],M)]
    ]});
  }else{
    const cc=DATA.C[CUR]||{};
    drawChart('ch_reserve_conv',{title:`${CUR}: погашаемые обязательства эмитента (liab_conv) vs доступный резерв (res_conv), млн`,unit:'млн',series:[
      ['Погашаемые обязательства (liab_conv)',ptsFrom(cc.liab_conv,M)],
      ['Доступный резерв (res_conv)',ptsFrom(cc.res_conv,M)],
      ['Резерв ЦБ (cbm)',ptsFrom(cc.cbm,M)]
    ]});
    drawChart('ch_hoard_sep',{title:`${CUR}: кубышка населения vs цель, млн (отдельно от резерва ЦБ!)`,unit:'млн',series:[
      ['Металл населения',ptsFrom(cc.popm,M)],
      ['Доля металла %',ptsFrom(cc.popm_share,100)],
      ['Цель доли %',ptsFrom(cc.popm_target,100)]
    ]});
  }

  // 3. Dedicated world physical metal balance & market fill
  drawChart('ch_phys_gold',{title:'Мировой физический баланс золота, тов/нед',unit:'тов/нед',series:[
    ['Добыто',ptsFrom(S['m.prod_g'],1)],['Приход на счета',ptsFrom(S['m.buyw_g'],1)],
    ['Заказы рынков',ptsFrom(S['m.buyo_g'],1)],['Продажи рынков',ptsFrom(S['m.sello_g'],1)],
    ['Уход со счетов',ptsFrom(S['m.sellw_g'],1)]
  ]});
  drawChart('ch_phys_silver',{title:'Мировой физический баланс серебра, тов/нед',unit:'тов/нед',series:[
    ['Добыто',ptsFrom(S['m.prod_s'],1)],['Приход на счета',ptsFrom(S['m.buyw_s'],1)],
    ['Заказы рынков',ptsFrom(S['m.buyo_s'],1)],['Продажи рынков',ptsFrom(S['m.sello_s'],1)],
    ['Уход со счетов',ptsFrom(S['m.sellw_s'],1)]
  ]});
  drawChart('ch_metal_fill',{title:'Доля исполнения заказов металла на рынках (fill)',unit:'',series:[
    ['Исполнение золота',ptsFrom(S['k.fill_g'],1)],['Исполнение серебра',ptsFrom(S['k.fill_s'],1)]
  ]});
}

function renderRates(){
  const lbl=getScopeLabel();
  document.getElementById('ratesTitle').textContent='Ставки, инфляция и курсы — '+lbl;
  const metaEl=document.getElementById('ratesMeta');
  const metricPills=document.getElementById('ratesMetricPills');
  const fxPills=document.getElementById('ratesFxPills');
  const noteNom=document.getElementById('note_rates_nom');
  const noteReal=document.getElementById('note_rates_real');
  const noteBanks=document.getElementById('note_rates_banks');
  const noteFx=document.getElementById('note_rates_fx');
  const ibCountries=DATA.countries.filter(c=>DATA.C[c]&&DATA.C[c].ib_rate&&DATA.C[c].ib_rate.some(v=>v!=null&&v>0));
  const S=DATA.S;

  if(CUR==='WORLD'){
    if(metricPills)metricPills.hidden=false;
    if(fxPills)fxPills.hidden=false;
    const wInf=lastVal(S['a.infl_w']), wGr=lastVal(S['a.grate_w']), wReal=lastVal(S['a.real_w']);
    const wLr=lastVal(S['a.lrate_w']), wDr=lastVal(S['a.drate_w']);
    metaEl.innerHTML=`
      <span class="badge b-info">Мир: Суверенная доходность ${fpct(wGr,2)} · Инфляция ${fpct(wInf,2)} · Реальная ${fpct(wReal,2)}</span>
      <span class="badge b-info">Банки мира: Кредит ${fpct(wLr,2)} · Депозит ${fpct(wDr,2)} · Спред ${wLr!=null&&wDr!=null?fpct(wLr-wDr,2):'—'}</span>
      <span class="badge ${ibCountries.length?'b-ok':'b-warn'}">Стран с межбанком без ЦБ (ib_rate): ${ibCountries.length} / ${DATA.countries.length}</span>
    `;
    // 1. Nominal rate — ONLY 1 selected metric across top-6 countries
    const mCfg={
      base_rate:{title:'Ключевая ставка ЦБ (base_rate) — топ-6 стран, % годовых',list:DATA.big.slice(0,6),key:'base_rate',
        desc:'Показан один показатель — ключевая ставка центрального банка (<code>base_rate</code>, % годовых) по 6 крупнейшим державам.'},
      grate:{title:'Суверенная доходность (grate) — топ-6 стран, % годовых',list:DATA.big.slice(0,6),key:'grate',
        desc:'Показан один показатель — эффективная номинальная доходность госдолга (<code>grate</code>, % годовых) по 6 крупнейшим державам.'},
      ib_rate:{title:'Межбанковская ставка (ib_rate) — топ-6 стран без ЦБ, % годовых',list:ibCountries.slice(0,6),key:'ib_rate',
        desc:`Показан один показатель — межбанковская ставка (<code>ib_rate</code>, % годовых) по топ-6 из ${ibCountries.length} стран без ЦБ (<code>law_ld_cb_none</code>).`}
    }[CUR_RATE_METRIC]||{title:'Ключевая ставка ЦБ (base_rate), %',list:DATA.big.slice(0,6),key:'base_rate',desc:''};
    drawChart('ch_rates_nom',{title:mCfg.title,unit:'% год.',series:
      mCfg.list.map(c=>[c,ptsFrom((DATA.C[c]||{})[mCfg.key],100)])
    });
    if(noteNom)noteNom.innerHTML=`${mCfg.desc}<span class="formula">Суверенная доходность (grate) = Базовая ставка (ЦБ или межбанк) + премия за риск</span>`;

    // 2. Inflation (CPI) & Real rate — world weighted averages (2 clean lines)
    drawChart('ch_rates_real',{title:'Мировая инфляция, реальная кредитная ставка и суверенная доходность, % годовых',unit:'% год.',freeY:true,series:[
      ['Годовая инфляция (CPI)',ptsFrom(S['a.infl_w'],100)],
      ['Реальная кредитная ставка',ptsFrom(S['a.real_w'],100)],
      ['Суверенная доходность',ptsFrom(S['a.grate_w'],100)]
    ]});
    if(noteReal)noteReal.innerHTML=`Инфляция и суверенная доходность взвешены по ВВП, кредитная ставка — по уровням банков. При спокойной номинальной ставке реальная зеркально повторяет инфляцию (рост CPI снижает r_real, дефляция повышает).<span class="formula">Реальная ставка = Кредитная ставка − Годовая инфляция (CPI)</span>`;

    // 3. Bank rates & spread — world level-weighted pair
    drawChart('ch_rates_banks',{title:'Банковские ставки мира (lrate vs dep_rate) и спред, % годовых',unit:'% год.',series:[
      ['Кредитная ставка (lrate)',ptsFrom(S['a.lrate_w'],100)],
      ['Депозитная ставка (dep_rate)',ptsFrom(S['a.drate_w'],100)],
      ['Банковский спред',diffPts(S['a.lrate_w'],S['a.drate_w'],100)]
    ]});
    if(noteBanks)noteBanks.innerHTML=`Средневзвешенные по уровням банков ставки по кредитам (<code>lrate</code>) и вкладам (<code>dep_rate</code>) в % годовых. Спред формирует процентную маржу банков и расширяется при росте риска или нехватке капитала.<span class="formula">Банковский спред = Кредитная ставка (lrate) − Депозитная ставка (dep_rate)</span>`;

    // 4. FX & Parity / Reserve Cover — ONLY 1 selected metric across top-6 countries
    if(CUR_FX_METRIC==='strength'){
      drawChart('ch_rates_fx',{title:'Отклонение курса от паритета (strength) — топ-6 держав',unit:'× паритет',freeY:true,
        refLines:[{val:1,label:'паритет 1.00',col:'--mut'}],
        series:DATA.big.slice(0,6).map(c=>[c,ptsFrom((DATA.C[c]||{}).fx_strength,1)])
      });
    }else{
      drawChart('ch_rates_fx',{title:'Покрытие конвертируемых обязательств резервами (cover) — топ-6 держав',unit:'доля',
        series:DATA.big.slice(0,6).map(c=>[c,ptsFrom((DATA.C[c]||{}).cover,1)])
      });
    }
    if(noteFx)noteFx.innerHTML=`Курс <code>strength = 1,00</code> означает паритет; выход за золотые точки запускает отток металла по клирингу. Покрытие <code>cover</code> отражает запас резервов к конвертируемым обязательствам.<span class="formula">cover = res_conv / liab_conv · Падение cover ниже порога → риск остановки размена (crisis_fx) и девальвации</span>`;
  }else{
    if(metricPills)metricPills.hidden=true;
    if(fxPills)fxPills.hidden=true;
    const cc=DATA.C[CUR]||{}, e=DATA.end[CUR]||{};
    const rsrcCode=Math.round(e.rate_src||0);
    const rsrc=DATA.rate_src_labels[rsrcCode]||'Не задан';
    const std=DATA.std_labels[Math.round(e.std!=null?e.std:(lastVal(cc.fx_std)||0))]||'—';
    const crisis=lastVal(cc.fx_crisis)||0;
    const br=e.base_rate, ib=e.ib_rate, gr=e.grate, inf=lastVal(cc.infl);
    const hasIb=!!(cc.ib_rate&&cc.ib_rate.some(v=>v!=null&&v>0));
    const hasCb=(e.cb!=null&&e.cb>0)||[2,3,4,5].includes(rsrcCode);
    const ibLabel=hasIb?fpct(ib,2):(hasCb?'н/д (есть ЦБ)':'0,00%');
    const effRate=lastVal(cc.lrate);
    const realRate=(effRate!=null&&inf!=null)?(effRate-inf):null;
    const gpm=lastVal(cc.fx_gpm);
    metaEl.innerHTML=`
      <span class="badge b-info">Стандарт: ${escH(std)}</span>
      <span class="badge b-info">Источник ставки: ${escH(rsrc)}</span>
      <span class="badge ${crisis>0?'b-bad':'b-ok'}">${crisis>0?'Остановка размена / Кризис':'Размен в норме'}</span>
      <span class="badge b-info">Ключевая: ${fpct(br,2)} · Межбанк: ${ibLabel} · Эфф.: ${fpct(gr,2)} · Инфляция: ${fpct(inf,2)} · Реальная: ${fpct(realRate,2)}${gpm!=null?' · Золотой паритет (gpm): '+fx(gpm):''}</span>
    `;

    // 1. Nominal rates (1-3 clean lines for this country)
    const nomSer=[];
    if(cc.base_rate&&cc.base_rate.some(v=>v!=null&&v>0))nomSer.push(['Ключевая ЦБ (base_rate)',ptsFrom(cc.base_rate,100)]);
    if(cc.grate&&cc.grate.some(v=>v!=null))nomSer.push(['Суверенная доходность (grate)',ptsFrom(cc.grate,100)]);
    if(hasIb)nomSer.push(['Межбанк (ib_rate)',ptsFrom(cc.ib_rate,100)]);
    drawChart('ch_rates_nom',{title:`Номинальные ставки — ${CUR}, % годовых`,unit:'% год.',series:nomSer});
    if(noteNom)noteNom.innerHTML=`Номинальные процентные ставки страны <b>${escH(CUR)}</b> (% годовых). ${hasCb?'Базовую ставку задаёт ЦБ (<code>base_rate</code>).':'Без ЦБ ориентиром служит межбанковская ставка (<code>ib_rate</code>).'}<span class="formula">Суверенная доходность (grate) = Базовая ставка (base_rate или ib_rate) + премия за риск</span>`;

    // 2. Inflation (CPI) & Real rate (2 clean lines)
    const realPts=[];
    const baseArr=cc.lrate;
    if(baseArr&&cc.infl){
      for(let i=0;i<T.length;i++){
        const r=baseArr[i];
        if(r!=null&&cc.infl[i]!=null)realPts.push([T[i],(r-cc.infl[i])*100]);
      }
    }
    drawChart('ch_rates_real',{title:`Инфляция (CPI) и реальная ставка (r_real) — ${CUR}, % годовых`,unit:'% год.',freeY:true,series:[
      ['Годовая инфляция (CPI)',ptsFrom(cc.infl,100)],
      ['Реальная ставка (r_real)',realPts]
    ]});
    if(noteReal)noteReal.innerHTML=`Годовая инфляция потребительских цен (CPI, % годовых) и реальная ставка (% годовых). При спокойной номинальной ставке реальная ставка зеркально повторяет инфляцию (рост CPI снижает r_real, дефляция повышает).<span class="formula">Реальная ставка = Кредитная ставка − Годовая инфляция (CPI)</span>`;

    // 3. Bank rates & spread (clean level-weighted pair + spread)
    const bser=[];
    if(cc.lrate)bser.push(['Кредитная ставка (lrate)',ptsFrom(cc.lrate,100)]);
    if(cc.dep_rate)bser.push(['Депозитная ставка (dep_rate)',ptsFrom(cc.dep_rate,100)]);
    if(cc.lrate&&cc.dep_rate)bser.push(['Банковский спред',diffPts(cc.lrate,cc.dep_rate,100)]);
    drawChart('ch_rates_banks',{title:`Банковские ставки и спред (lrate vs dep_rate) — ${CUR}, % годовых`,unit:'% год.',series:bser});
    const bk=cc._bk||{};
    const kindSummary=Object.keys(bk).map(k=>{
      const lr=lastVal(bk[k].lrate), dr=lastVal(bk[k].rate);
      return `${k}: кред. ${fpct(lr,2)} / деп. ${fpct(dr,2)}`;
    }).join(' · ');
    if(noteBanks)noteBanks.innerHTML=`Средневзвешенные банковские ставки страны (% годовых). ${kindSummary?'По типам на конец: '+escH(kindSummary)+'.':''}<span class="formula">Банковский спред = Кредитная ставка (lrate) − Депозитная ставка (dep_rate)</span>`;

    // 4. FX & parity deviation + reserve cover (compatible dimensionless scale)
    const fxSer=[];
    if(cc.fx_strength)fxSer.push(['Курс к паритету (strength)',ptsFrom(cc.fx_strength,1)]);
    if(cc.cover)fxSer.push(['Покрытие резервами (cover)',ptsFrom(cc.cover,1)]);
    drawChart('ch_rates_fx',{title:`Курс валюты (strength) и покрытие резервами (cover) — ${CUR}`,unit:'коэфф.',freeY:true,
      refLines:cc.fx_strength?[{val:1,label:'паритет 1.00',col:'--mut'}]:[],
      series:fxSer
    });
    if(noteFx)noteFx.innerHTML=`Отклонение рыночного курса от монетного паритета (<code>strength = 1,00</code> — паритет) и коэффициент покрытия резервами (<code>cover</code>). Выход курса за золотые точки запускает пересылку металла в клиринге.<span class="formula">cover = res_conv / liab_conv · Падение cover ниже порога → риск остановки размена (crisis_fx) и девальвации</span>`;
  }
}

function renderExchanges(){
  const x=DATA.X[CUR_XCH]||{};
  drawChart('ch_xch_to',{title:`Оборот биржи по классам — ${CUR_XCH||'мир'}, тыс. в золоте`,unit:'тыс.',series:[
    ['Всего (to_g)',ptsFrom(x.to_g,1e-3)],['Валюта / FX (to_fx_g)',ptsFrom(x.to_fx_g,1e-3)],
    ['Облигации (to_b_g)',ptsFrom(x.to_b_g,1e-3)],['Акции (to_s_g)',ptsFrom(x.to_s_g,1e-3)],['Секторные акции (to_e_g)',ptsFrom(x.to_e_g,1e-3)],['Паи фондов (to_f_g)',ptsFrom(x.to_f_g,1e-3)],
    ['Арбитраж фондов (fund_arb)',ptsFrom(x.fund_arb,1e-3)]
  ]});
  drawChart('ch_xch_liq',{title:`Ликвидность стаканов (bid_vol / ask_vol) и капитализация — ${CUR_XCH||'мир'}`,unit:'тыс. зол.',series:[
    ['Заявки покупки (bid_vol)',ptsFrom(x.bid_vol,1e-3)],['Заявки продажи (ask_vol)',ptsFrom(x.ask_vol,1e-3)],
    ['Капитализация (cap_g)',ptsFrom(x.cap_g,1e-3)]
  ]});
  drawChart('ch_xch_heat',{title:`Перегрев (heat), NAV и заморозка — ${CUR_XCH||'мир'}`,unit:'×',series:[
    ['Перегрев (heat)',ptsFrom(x.heat,1)],['NAV',ptsFrom(x.nav,1)]
  ]});
}

function renderCrises(){
  const lbl=getScopeLabel();
  document.getElementById('crTitle').textContent='Доверие к деньгам, радикалы, паники и шоки — '+lbl;
  const noteTrust=document.getElementById('note_cr_trust');
  const noteRad=document.getElementById('note_cr_rad');
  const noteLoss=document.getElementById('note_cr_loss');
  const sumEl=document.getElementById('crisisSummary');
  const S=DATA.S;

  if(CUR==='WORLD'){
    // 1. Trust (0..1)
    drawChart('ch_cr_trust',{title:'Доверие к деньгам мира (trust, шкала 0..1)',unit:'0..1',yMin:0,yMax:1,
      refLines:[{val:0.75,label:'порог паники 0.75',col:'--bad'}],
      series:[
        ['Средневзвешенное доверие (по ВВП)',ptsFrom(S['a.trust_w'],1)],
        ['Минимум среди ведущих держав',ptsFrom(S['a.trust_min'],1)]
      ]
    });
    if(noteTrust)noteTrust.innerHTML=`Шкала доверия к бумажным деньгам от <code>0</code> до <code>1</code>. Пунктирная линия <code>0,75</code> — порог паники.<span class="formula">Доверие ↓ → Цель кубышки (popm_target) ↑, риск набега на вклады ↑; при trust &lt; 0,75 включается режим паники</span>`;

    // 2. Radicals (%) & countries in panic
    drawChart('ch_cr_rad',{title:'Радикалы мира (% населения, взв. по ВВП) и число стран в панике',unit:'% / шт.',series:[
      ['Радикалы мира (% населения)',ptsFrom(S['a.rad_w'],100)],
      ['Стран в панике (шт.)',ptsFrom(S['a.panic_cnt'],1)]
    ]});
    if(noteRad)noteRad.innerHTML=`Доля радикалов в населении мира (% взв. по ВВП) и количество стран в активной денежной панике (шт.).<span class="formula">Потери богатства населения (add_pop_wealth ↓) + инфляция / банкротства → рост радикалов и падение лоялистов в ванили</span>`;

    // 3. Pop losses (U/M/L) & credit crunch
    drawChart('ch_cr_loss',{title:'Потери населения мира (add_pop_wealth: U / M / L) и кредитное сжатие',unit:'уровни / шт.',series:[
      ['Высший слой (U)',ptsFrom(S['hl.u'],1)],
      ['Средний слой (M)',ptsFrom(S['hl.m'],1)],
      ['Низший слой (L)',ptsFrom(S['hl.l'],1)],
      ['Стран в кредит. сжатии / дистрессе',ptsFrom(S['a.crunch_cnt'],1)],
      ['Компаний в дистрессе',ptsFrom(S['a.co_distress'],1)]
    ]});
    if(noteLoss)noteLoss.innerHTML=`Единицы: сумма списанных уровней богатства (<code>add_pop_wealth</code>) по стратам <b>U / M / L</b> и число стран/компаний в дистрессе (<code>credit_crunch</code>).<span class="formula">Канал в ваниль: потери вкладчиков и держателей денег → add_pop_wealth(U/M/L) → падение SoL и рост радикалов; нехватка свободного кредита → модификатор zz_ef_credit_crunch</span>`;
  }else{
    const cc=DATA.C[CUR]||{};
    const pNow=lastVal(cc.panic)||0, tNow=lastVal(cc.trust), rNow=lastVal(cc.radical);
    // 1. Trust (0..1) with 0.75 threshold
    drawChart('ch_cr_trust',{title:`Доверие к деньгам (trust, шкала 0..1) — ${CUR}`,unit:'0..1',yMin:0,yMax:1,
      refLines:[{val:0.75,label:'порог паники 0.75',col:'--bad'}],
      series:[['Доверие к деньгам (trust)',ptsFrom(cc.trust,1)]]
    });
    if(noteTrust)noteTrust.innerHTML=`Шкала доверия к деньгам от <code>0</code> до <code>1</code> для <b>${escH(CUR)}</b> (на конец: <b>${tNow!=null?fx(tNow):'—'}</b>, статус: <b>${pNow>0?'ПАНИКА':'спокойно'}</b>).<span class="formula">Доверие ↓ → Цель кубышки (popm_target) ↑, риск набега на вклады ↑; при trust &lt; 0,75 включается паника</span>`;

    // 2. Radicals & Loyalists (% of population)
    drawChart('ch_cr_rad',{title:`Радикалы и лоялисты (% населения) — ${CUR}`,unit:'% нас.',series:[
      ['Радикалы (% населения)',ptsFrom(cc.radical,100)],
      ['Лоялисты (% населения)',ptsFrom(cc.loyalist,100)]
    ]});
    if(noteRad)noteRad.innerHTML=`Доля радикалов (на конец: <b>${fpct(rNow,1)}</b>) и лоялистов в населении страны (%). Отделено от шкалы доверия <code>0..1</code>.<span class="formula">Потери богатства (add_pop_wealth ↓) + паники и банкротства → рост радикалов в ванили</span>`;

    // 3. Pop losses (U/M/L) & credit crunch
    const lser=[
      ['Высший слой (U)',ptsFrom(cc.hl_u,1)],
      ['Средний слой (M)',ptsFrom(cc.hl_m,1)],
      ['Низший слой (L)',ptsFrom(cc.hl_l,1)],
      ['Компаний в дистрессе',ptsFrom(cc.co_distress,1)]
    ];
    if(cc.bk_over)lser.push(['Перегрузка кредита (bk_over)',ptsFrom(cc.bk_over,1)]);
    drawChart('ch_cr_loss',{title:`Потери населения (add_pop_wealth: U / M / L) и кредитное сжатие — ${CUR}`,unit:'уровни / шт.',series:lser});
    if(noteLoss)noteLoss.innerHTML=`Списания богатства населения (<code>add_pop_wealth</code>, уровни по стратам <b>U / M / L</b>) и индикаторы кредитного сжатия (<code>credit_crunch</code>, дистресс компаний).<span class="formula">Канал в ваниль: списания по вкладам/бумагам → add_pop_wealth(U/M/L) → падение SoL и радикализация; дефицит свободного кредита → zz_ef_credit_crunch</span>`;
  }

  // Summary by shock type (for current scope: WORLD or selected country)
  const scopeRows=DATA.crises.filter(r=>CUR==='WORLD'||r[1]===CUR);
  const labels={panic:'Паника',bank_fail:'Банкротство банка',bank_loss:'Потери вкладчиков',default:'Дефолт',std_switch:'Смена стандарта',parity:'Девальвация',crisis_fx:'Валютный кризис',rev:'Революция/сецессия',xch_freeze:'Заморозка биржи',je:'Дневник FORK-40'};
  const cnts={};
  let totCbLoss=0;
  scopeRows.forEach(r=>{
    cnts[r[2]]=(cnts[r[2]]||0)+1;
    if(r[5]!=null&&isFinite(r[5]))totCbLoss+=r[5];
  });
  if(sumEl){
    const keys=['bank_fail','panic','bank_loss','default','crisis_fx','std_switch','parity','je','rev','xch_freeze'];
    const parts=keys.filter(k=>cnts[k]).map(k=>`<span class="badge ${['bank_fail','bank_loss','default','crisis_fx'].includes(k)?'b-bad':'b-warn'}">${escH(labels[k]||k)}: ${cnts[k]}</span>`);
    if(cnts.bank_fail)parts.push(`<span class="badge b-info">Суммарный убыток ЦБ (cb_loss): ${fm(totCbLoss)}</span>`);
    sumEl.innerHTML=parts.length?parts.join(' '):'<span class="badge b-ok">Шоков за период не зафиксировано</span>';
  }

  // Filterable timeline table (top-15 + expand) with dedicated cb_loss column
  const tb=document.getElementById('crisisBody');
  const crBtn=document.getElementById('crisisMore');
  const rows=scopeRows.filter(r=>CUR_CRISIS_TYPE==='all'||r[2]===CUR_CRISIS_TYPE);
  tb.innerHTML=rows.map((r,i)=>{
    const cbl=(r[5]!=null&&isFinite(r[5]))?fm(r[5]):'—';
    return `<tr${i>=15?' class="xrow" hidden':''}><td style="white-space:nowrap">${escH(r[0])}</td><td>${escH(r[1])}</td><td><span class="badge b-${r[3]==='bad'?'bad':'warn'}">${escH(labels[r[2]]||r[2])}</span></td><td class="n">${cbl}</td><td>${escH(r[4])}</td></tr>`;
  }).join('')||'<tr><td colspan="5" class="empty">Нет событий по фильтру.</td></tr>';
  if(crBtn){
    if(rows.length>15){crBtn.hidden=false;crBtn.dataset.open='0';crBtn.dataset.tot=rows.length;crBtn.textContent=`Показать все (${rows.length})`;}
    else{crBtn.hidden=true;}
  }
}

function renderIntl(){
  const S=DATA.S, M=1e-6;
  drawChart('ch_clr_world',{title:'Международный клиринг мира (EFN|WORLD), тыс.',unit:'тыс.',series:[
    ['Пересланный металл',ptsFrom(S['n.metal'],1e-3)],
    ['Отложенные требования (debt)',ptsFrom(S['n.debt'],1e-3)],
    ['Неоплачено (unpaid)',ptsFrom(S['n.unpaid'],1e-3)],
    ['Зачёт (x)',ptsFrom(S['n.x'],1e-3)],
    ['Комиссии (fee)',ptsFrom(S['n.fee'],1e-3)]
  ]});
  if(CUR!=='WORLD'){
    const cc=DATA.C[CUR]||{};
    drawChart('ch_clr_cty',{title:`Клиринг страны — ${CUR}, тыс.`,unit:'тыс.',series:[
      ['Металл (clr_metal)',ptsFrom(cc.fx_clr_metal,1e-3)],['Поток Юма (clr_hume)',ptsFrom(cc.fx_clr_hume,1e-3)],
      ['Оплачено (clr_paid)',ptsFrom(cc.fx_clr_paid,1e-3)],['Получено (clr_got)',ptsFrom(cc.fx_clr_got,1e-3)],
      ['Отложено в долг (clr_debt)',ptsFrom(cc.fx_clr_debt,1e-3)]
    ]});
  }else{
    drawChart('ch_clr_cty',{title:'Мировая торговля и клиринг (EFG|WORLD), млн',unit:'млн',series:[
      ['Мировой экспорт',ptsFrom(S['g.wexp'],M)],['Мировой импорт',ptsFrom(S['g.wimp'],M)],
      ['Поток Юма (|hume|)',ptsFrom(S['g.hume_abs'],M)]
    ]});
  }
}

function renderProfile(){
  const el=document.getElementById('profContainer');
  if(!DATA.profile){
    el.innerHTML='<div class="empty">Файл <code>profile.csv</code> не передан и не найден рядом с логом. Запустите с <code>--profile path/to/profile.csv</code> для анализа реального CPU.</div>';
    return;
  }
  const P=DATA.profile;
  const M=P.meta||{};
  let html=`<div class="kpis">
    <div class="kpi"><div class="kl">Файл профиля</div><div class="kv" style="font-size:.9rem">${escH(M.file||'profile.csv')}</div><div class="ks">${M.capture_s} с · ${M.ticks} тиков</div></div>
    <div class="kpi"><div class="kl">Планировщик (zz_ef_sched_day)</div><div class="kv">${fms(M.sched_root_ms)} мс/тик</div><div class="ks">корень цикла форка</div></div>
    <div class="kpi"><div class="kl">Форк в корне (ld_*)</div><div class="kv">${fms(M.fork_root_ms)} мс/тик</div><div class="ks">${fx(M.fork_pct)}% от всех скриптов (${fms(M.total_incl_ms)} мс/тик)</div></div>
    <div class="kpi"><div class="kl">Ваниль / PSC в корне</div><div class="kv">${fms(M.vanilla_root_ms)} / ${fms(M.psc_root_ms)} мс/тик</div><div class="ks">inclusive по корневым вызовам</div></div>
  </div>`;

  if(CUR_PROF_VIEW==='overview'){
    const subs=P.sched_subsystems||[];
    const maxS=Math.max(...subs.map(r=>r.incl_ms||0),0.01);
    html+='<h4 class="prof-sub-h">10 корневых подсистем планировщика (<code>ld_sched_*</code>)</h4><div style="margin:6px 0 12px">';
    subs.forEach(r=>{
      const v=r.incl_ms||0, w=Math.max(1,100*v/maxS);
      html+=`<div class="bar-row"><div><code>${escH(r.sub)}</code> <span style="font-size:11px;color:var(--mut)">(${escH(r.loc)})</span><div style="font-size:11.5px;color:var(--mut)">${escH(r.desc)}</div></div><div class="bar-track"><div class="bar-fill bar-fork" style="width:${w.toFixed(1)}%"></div></div><div class="n" style="font-family:var(--mono);text-align:right"><b>${fms(v)} мс/тик</b> (${fx(r.pct_sched)}%)</div></div>`;
    });
    html+='</div><div class="tw"><table><thead><tr><th>Подсистема</th><th>Точка входа</th><th>Расшифровка</th><th class="n">мс/тик (incl)</th><th class="n">% от планир.</th><th class="n">% от корня</th><th class="n">Вызовы</th></tr></thead><tbody>';
    subs.forEach(r=>{
      html+=`<tr><td><code>${escH(r.sub)}</code></td><td><code>${escH(r.loc)}</code></td><td>${escH(r.desc)}</td><td class="n"><b>${fms(r.incl_ms)}</b></td><td class="n">${fx(r.pct_sched)}%</td><td class="n">${fx(r.pct_root)}%</td><td class="n">${fm(r.calls)}</td></tr>`;
    });
    html+='</tbody></table></div>';

    // Top-15 hottest fork lines
    const fhot=P.fork_hotspots||[];
    html+='<h4 class="prof-sub-h">Топ-15 самых горячих строк форка (exclusive hotspots + горячие блоки)</h4>';
    if(fhot.length){
      const maxF=Math.max(...fhot.map(r=>(r.metric==='excl'?r.excl_ms:r.incl_ms)||0),0.01);
      html+='<div style="margin:6px 0 10px">';
      fhot.slice(0,10).forEach(r=>{
        const isE=r.metric==='excl', v=isE?r.excl_ms:r.incl_ms, w=Math.max(1,100*v/maxF);
        const lbl=r.file+(r.line?':'+r.line:'');
        html+=`<div class="bar-row"><div><code>${escH(lbl)}</code> <span class="badge ${isE?'b-warn':'b-info'}">${isE?'excl':'incl'}</span><div style="font-size:11.5px;color:var(--mut)">${escH(r.desc)}</div></div><div class="bar-track"><div class="bar-fill bar-fork" style="width:${w.toFixed(1)}%"></div></div><div class="n" style="font-family:var(--mono);text-align:right"><b>${fms(v)} мс/тик</b> (${fx(r.pct)}%)</div></div>`;
      });
      html+='</div><div class="tw"><table><thead><tr><th>Тип</th><th>Файл / строка</th><th>Расшифровка</th><th class="n">мс/тик (excl)</th><th class="n">мс/тик (incl)</th><th class="n">Доля %</th><th class="n">Вызовы</th></tr></thead><tbody>';
      fhot.forEach(r=>{
        const lbl=r.file+(r.line?':'+r.line:'');
        html+=`<tr><td><span class="badge ${r.metric==='excl'?'b-warn':'b-info'}">${r.metric==='excl'?'hot excl':'block incl'}</span></td><td><code>${escH(lbl)}</code></td><td>${escH(r.desc)}</td><td class="n"><b>${fms(r.excl_ms)}</b></td><td class="n">${fms(r.incl_ms)}</td><td class="n">${fx(r.pct)}%</td><td class="n">${fm(r.calls)}</td></tr>`;
      });
      html+='</tbody></table></div>';
    }

    // Comparison with Top-5 Vanilla
    const vIncl=P.vanilla_top5_incl||[], vExcl=P.vanilla_top5_excl||[];
    html+='<h4 class="prof-sub-h">Сравнение с Топ-5 ванили</h4><div class="grid2">';
    html+='<div><div style="font-size:12px;color:var(--mut);margin-bottom:4px"><b>Топ-5 ванили (Inclusive в корне)</b></div><div class="tw"><table><thead><tr><th>Файл / строка</th><th>Расшифровка</th><th class="n">мс/тик</th><th class="n">Доля %</th><th class="n">Вызовы</th></tr></thead><tbody>';
    html+=vIncl.map(r=>`<tr><td><code>${escH(r.file+(r.line?':'+r.line:''))}</code></td><td>${escH(r.desc)}</td><td class="n"><b>${fms(r.incl_ms)}</b></td><td class="n">${fx(r.pct)}%</td><td class="n">${fm(r.calls)}</td></tr>`).join('')||'<tr><td colspan="5" class="empty">Нет данных</td></tr>';
    html+='</tbody></table></div></div>';
    html+='<div><div style="font-size:12px;color:var(--mut);margin-bottom:4px"><b>Топ-5 ванили (Exclusive hotspots)</b></div><div class="tw"><table><thead><tr><th>Файл / строка</th><th>Расшифровка</th><th class="n">мс/тик</th><th class="n">Доля %</th><th class="n">Вызовы</th></tr></thead><tbody>';
    html+=vExcl.map(r=>`<tr><td><code>${escH(r.file+(r.line?':'+r.line:''))}</code></td><td>${escH(r.desc)}</td><td class="n"><b>${fms(r.excl_ms)}</b></td><td class="n">${fx(r.pct)}%</td><td class="n">${fm(r.calls)}</td></tr>`).join('')||'<tr><td colspan="5" class="empty">Нет данных</td></tr>';
    html+='</tbody></table></div></div></div>';
    el.innerHTML=html;
    return;
  }

  const rows=CUR_PROF_VIEW==='callees'?P.callees:(CUR_PROF_VIEW==='callers'?P.callers:P.by_file);
  const valKey=CUR_PROF_VIEW==='callers'?'excl_ms':'incl_ms';
  const pctKey=CUR_PROF_VIEW==='by_file'?'pct_incl':'pct';
  const maxV=Math.max(...rows.map(r=>r[valKey]||0),0.001);
  html+='<div style="margin:10px 0 14px">';
  rows.slice(0,16).forEach(r=>{
    const v=r[valKey]||0, pct=r[pctKey]||0, w=Math.max(1,100*v/maxV);
    const cls=r.cat==='Форк'?'bar-fork':(r.cat==='PSC'?'bar-psc':'bar-van');
    const lbl=r.file+(r.line?':'+r.line:'');
    html+=`<div class="bar-row"><div><code>${escH(lbl)}</code><div style="font-size:11.5px;color:var(--mut)">${escH(r.desc)}</div></div><div class="bar-track"><div class="bar-fill ${cls}" style="width:${w.toFixed(1)}%"></div></div><div class="n" style="font-family:var(--mono);text-align:right"><b>${fms(v)} мс/тик</b> (${fx(pct)}%)</div></div>`;
  });
  html+='</div><div class="tw"><table><thead><tr><th>Категория</th><th>Файл / строка</th><th>Расшифровка</th><th class="n">мс/тик (incl)</th><th class="n">мс/тик (excl)</th><th class="n">Доля %</th><th class="n">Вызовы</th></tr></thead><tbody>';
  rows.forEach(r=>{
    const bcls=r.cat==='Форк'?'b-info':(r.cat==='PSC'?'b-warn':'b-ok');
    html+=`<tr><td><span class="badge ${bcls}">${escH(r.cat)}</span></td><td><code>${escH(r.file+(r.line?':'+r.line:''))}</code></td><td>${escH(r.desc)}</td><td class="n">${fms(r.incl_ms)}</td><td class="n">${fms(r.excl_ms)}</td><td class="n">${fx(r[pctKey])}%</td><td class="n">${fm(r.calls)}</td></tr>`;
  });
  html+='</tbody></table></div>';
  el.innerHTML=html;
}

function renderStaticCharts(){
  const S=DATA.S, M=1e-6;
  drawChart('ch_leak_other',{title:'«Прочее» мира (пул + казна) нарастающим итогом, млн',unit:'млн',series:[
    ['Всего «прочее»',ptsFrom(S['w.other'],M)],['В т.ч. казна',ptsFrom(S['w.other_tr'],M)],
    ['Выкуп уровней (пул)',ptsFrom(S['l.lvl_pool'],M)],['Выкуп уровней (казна)',ptsFrom(S['l.lvl_tr'],M)]
  ]});
  drawChart('ch_leak_gap',{title:'Дрейф движка и разрыв рыночных ордеров ванили нарастающим итогом, млн',unit:'млн',series:[
    ['Статья «движок: оплачено сверх продаж»',cumPts(S['r.eng_gap'],M)],
    ['Разрыв рынков ванили (Σ sell−buy × цена)',cumPts(S['r.mkt_gap'],M)],
    ['В т.ч. фин. товары',cumPts(S['r.gap_fin'],M)],
    ['В т.ч. PSC',cumPts(S['r.gap_psc'],M)],
    ['В т.ч. металл',cumPts(S['r.gap_metal'],M)]
  ]});
  drawChart('ch_mrest',{title:'Сверка физической массы металла мира (должна быть 0), тыс. товара',unit:'тыс.',series:[
    ['Золото (rest_g)',ptsFrom(S['m.rest_g'],1e-5)],['Серебро (rest_s)',ptsFrom(S['m.rest_s'],1/775e3)]
  ]});
  drawChart('ch_spd',{title:'Скорость прогона: секунд реального времени на игровой месяц',unit:'с/мес',series:[
    ['Скорость прогона',S.spd||[]]
  ]});
  drawChart('ch_ops',{title:'Рост числа объектов модели (× к 1-му году) — НЕ замер CPU!',unit:'×',series:DATA.ops_idx||[]});
}

function renderAllDynamic(){
  renderDiagBanner();
  renderSubjects();
  renderMoney();
  renderAssets();
  renderRates();
  renderExchanges();
  renderCrises();
  renderIntl();
}

// Tabs
document.querySelectorAll('nav.tabs button').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('nav.tabs button').forEach(b=>b.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p=>p.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('tab_'+btn.dataset.tab).classList.add('active');
  });
});

// Subject sub-pills
document.querySelectorAll('#subjPills button').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('#subjPills button').forEach(b=>b.classList.remove('active'));
    btn.classList.add('active');
    CUR_SUBJ=btn.dataset.subj;
    renderSubjects();
  });
});

// Asset sub-pills
document.querySelectorAll('#assetPills button').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('#assetPills button').forEach(b=>b.classList.remove('active'));
    btn.classList.add('active');
    CUR_ASSET=btn.dataset.asset;
    renderAssets();
  });
});

// Exchange sub-pills
document.querySelectorAll('#xchPills button').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('#xchPills button').forEach(b=>b.classList.remove('active'));
    btn.classList.add('active');
    CUR_XCH=btn.dataset.xch;
    renderExchanges();
  });
});

// Crisis filter pills
document.querySelectorAll('#crisisPills button').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('#crisisPills button').forEach(b=>b.classList.remove('active'));
    btn.classList.add('active');
    CUR_CRISIS_TYPE=btn.dataset.ctype;
    renderCrises();
  });
});

// Profile view pills
document.querySelectorAll('#profPills button').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('#profPills button').forEach(b=>b.classList.remove('active'));
    btn.classList.add('active');
    CUR_PROF_VIEW=btn.dataset.pview;
    renderProfile();
  });
});

// Tab 5 metric pills (World mode: 1 metric at a time)
document.querySelectorAll('#ratesMetricPills button').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('#ratesMetricPills button').forEach(b=>b.classList.remove('active'));
    btn.classList.add('active');
    CUR_RATE_METRIC=btn.dataset.rmetric;
    renderRates();
  });
});
document.querySelectorAll('#ratesFxPills button').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('#ratesFxPills button').forEach(b=>b.classList.remove('active'));
    btn.classList.add('active');
    CUR_FX_METRIC=btn.dataset.fxmetric;
    renderRates();
  });
});

// Theme toggle
const tbtn=document.getElementById('themeToggle');
tbtn.addEventListener('click',()=>{
  const cur=document.documentElement.getAttribute('data-theme');
  const next=cur==='dark'?'light':'dark';
  document.documentElement.setAttribute('data-theme',next);
  tbtn.textContent=next==='dark'?'Светлая тема':'Тёмная тема';
});

async function inflateJSON(encoded){
  const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
  return JSON.parse(await new Response(stream).text());
}

async function boot(){
  DATA=await inflateJSON(DATA_Z);
  if(DATA_C_Z){
    const [values, rows]=await inflateJSON(DATA_C_Z);
    DATA.C=Object.create(null);
    for(const [path, deltas] of rows){
      const key=path.pop();
      let parent=DATA.C;
      for(const part of path) parent=parent[part]??=(Object.create(null));
      let index=0;
      parent[key]=deltas===null?Object.create(null):deltas.map(delta=>values[index+=delta]);
    }
  }
  T=DATA.t;
  X0=T.length?Math.floor(T[0]):1836;
  X1=T.length?Math.ceil(T[T.length-1]+0.08):1848;
  CUR_XCH=DATA.xlist.length?DATA.xlist[0]:'';
  initCountrySelector();
  wireExpandables(document);
  renderStaticCharts();
  renderProfile();
  selectCountry('WORLD');
}
boot();
"""


def pack_country_series(countries):
    """Group similar metrics and delta-code indices into a shared numeric palette."""
    rows = []

    def collect(path, node):
        if isinstance(node, dict):
            if not node and path:
                rows.append((path, None))
            for key, child in node.items():
                collect([*path, key], child)
        else:
            rows.append((path, node))

    collect([], countries)
    rows.sort(key=lambda row: row[0][1:])
    values = [None, *sorted({v for _, series in rows if series for v in series if v is not None})]
    indices = {value: i for i, value in enumerate(values)}
    packed = []
    for path, series in rows:
        if series is None:
            packed.append((path, None))
            continue
        previous = 0
        deltas = []
        for value in series:
            index = indices[value]
            deltas.append(index - previous)
            previous = index
        packed.append((path, deltas))
    return values, packed


def render(D, out, base=None, title=None):
    S = D['S']
    t = S['t']
    chk = D['chk']
    title = title or f'Отчёт прогона {D["run"]}'

    # Block 1: Traffic Light metrics
    fe = sum(n for f, n in D['err'] if os.path.basename(f).startswith('ld_'))
    tot_err = sum(n for _, n in D['err'])
    bk_ok = chk.get('bank_sum_bad', 0) == 0 and chk.get('diff', 0) <= 0.01 and chk.get('mdiff', 0) <= 0.01
    br_ok = chk.get('branch_bad', 0) == 0 and chk.get('branch_diff', 0) <= 0.01
    met_ok = chk.get('efq', 0) == 0 and chk.get('mrest_g', 0) < 1.0 and chk.get('mrest_s', 0) < 1.0
    err_ok = fe == 0

    bk_badge = f'{chk.get("bank_sum_bad", 0)} / {chk.get("bank_sum_n", 0)}'
    br_badge = f'{chk.get("branch_bad", 0)} / {chk.get("branch_n", 0)}'
    met_badge = f'{chk.get("efq", 0)} / 0' if met_ok else f'{chk.get("efq", 0)} EFQ'

    # Engine drift & vanilla gap
    w_leak = D['mkt_world'][0] if D.get('mkt_world') else None
    w_gap = D['mkt_world'][1] if D.get('mkt_world') else None
    w_gdp = last_of(S.get('a.gdp')) or last_of(S.get('w.gdp'))
    w_m2 = last_of(S.get('w.m2')) or last_of(S.get('a.m2'))
    w_leak_pct_gdp = f'{100 * w_leak / w_gdp:.2f}% ВВП' if (w_leak is not None and w_gdp) else ''
    w_leak_pct_m2 = f'{100 * w_leak / w_m2:.2f}% M2' if (w_leak is not None and w_m2) else ''

    # Yearly comparison table (with optional --base)
    y_cols = [
        ('M2 мира', 'w.m2', 'last'),
        ('«Прочее»', 'w.other', 'last'),
        ('Пул', 'a.pool', 'last'),
        ('Металл нас.', 'a.popm', 'last'),
        ('Капитал банков', 'w.bkcap', 'last'),
        ('Госдолг мира', 'a.debt', 'last'),
        ('Облигации', 'a.bonds_abroad', 'last'),
    ]
    ys = {k: yearly(t, S.get(k), f) for _, k, f in y_cols}
    yb = {k: yearly(base['S']['t'], base['S'].get(k), f) for _, k, f in y_cols} if base else {}

    def spd_year(SS):
        out_s = {}
        for x, v in SS.get('spd') or []:
            out_s.setdefault(int(x), []).append(v)
        return {y: sum(v) / len(v) for y, v in out_s.items()}

    y_cols.append(('с / мес', 'spd', 'avg'))
    ys['spd'] = spd_year(S)
    if base:
        yb['spd'] = spd_year(base['S'])
    all_yrs = sorted({y for v in ys.values() for y in v})
    yr_rows = []
    for y in all_yrs:
        cells = []
        for _, k, _ in y_cols:
            v = fmt(ys[k].get(y))
            if base:
                v += f' / {fmt(yb.get(k, {}).get(y))}'
            cells.append(f'<td class="n">{v}</td>')
        yr_rows.append(f'<tr><td>{y}</td>{"".join(cells)}</tr>')

    # Ops yearly table
    oy = ops_year(S)
    oy_yrs = sorted({y for v in oy.values() for y in v})
    ops_rows = []
    for y in oy_yrs:
        ops_rows.append(f'<tr><td>{y}</td>' + ''.join(f'<td class="n">{fmt(oy[k].get(y))}</td>' for k, _ in OPS) + '</tr>')

    def cap_rows(rows_list, limit=15):
        out_r = []
        for idx_r, tr in enumerate(rows_list):
            if idx_r >= limit:
                tr = tr.replace('<tr>', '<tr class="xrow" hidden>', 1)
            out_r.append(tr)
        btn = f'<button type="button" class="more-btn" data-tot="{len(rows_list)}">Показать все ({len(rows_list)})</button>' if len(rows_list) > limit else ''
        return ''.join(out_r), btn

    # Exchanges table
    xlist = list(D['X'].keys())
    x_pills = ''.join(
        f'<button type="button" class="{"active" if i == 0 else ""}" data-xch="{esc(c)}">{esc(c)}</button>'
        for i, c in enumerate(xlist)
    )
    x_rows_list = []
    for c, d in D['xend'].items():
        fr = int(d.get('freeze', 0))
        fr_html = '<span class="badge b-ok">активна</span>' if fr == 0 else (
            '<span class="badge b-warn">след без биржи</span>' if fr < 0 else f'<span class="badge b-bad">заморожена ({fr})</span>'
        )
        bs = ' / '.join(fmt(d.get(f'b_{k}_g', 0)) for k in ('cb', 'bk', 'pp', 'tr'))
        ss = ' / '.join(fmt(d.get(f's_{k}_g', 0)) for k in ('cb', 'bk', 'pp', 'tr'))
        x_rows_list.append(
            f'<tr><td><b>{esc(c)}</b></td><td class="n">{fmt(d.get("_total"))}</td>'
            f'<td class="n">{fmt(d.get("cap_g"))}</td><td class="n">{d.get("heat", 0):.2f}</td>'
            f'<td class="n">{d.get("nav", 1):.3f}</td><td class="n">{fmt(d.get("bid_vol"))} / {fmt(d.get("ask_vol"))}</td>'
            f'<td class="n">{fmt(d.get("fund_arb"))}</td><td>{fr_html}</td>'
            f'<td class="n">{d.get("members", 0):.0f} ({100 * d.get("foreign", 0):.0f}%)</td>'
            f'<td class="n" style="font-size:11px">{bs}<br>{ss}</td></tr>'
        )
    x_rows_html, x_more = cap_rows(x_rows_list)

    # Monetary unions table
    mu_rows_list = [
        f'<tr><td>#{r["union"]}</td><td>{"<b>Глава</b>" if r["head"] else "Участник"}</td>'
        f'<td>{esc(r["country"])}</td><td><code>{esc(r["code"])}</code></td>'
        f'<td>{esc(STD_LABELS.get(r["std"], str(r["std"])))}</td>'
        f'<td class="n">{r["parity"]:.4f}</td><td class="n">{r["cover"]:.3f}</td><td>{esc(r["date"])}</td></tr>'
        for r in (D.get('mu_rows') or [])
    ]
    mu_rows_html, mu_more = cap_rows(mu_rows_list)
    if not mu_rows_html:
        mu_rows_html = '<tr><td colspan="8" class="empty">Валютных союзов не зафиксировано.</td></tr>'

    mu_ev_list = [
        f'<tr><td>{esc(r[0])}</td><td>{esc(r[1])}</td><td><code>{esc(r[2])}</code></td><td>{esc(r[3])}</td></tr>'
        for r in (D.get('mu_events') or [])
    ]
    mu_ev_html, mu_ev_more = cap_rows(mu_ev_list)
    if not mu_ev_html:
        mu_ev_html = '<tr><td colspan="4" class="empty">Событий союзов нет.</td></tr>'

    # Market gap vs leak_cum table
    mkt_rows_list = []
    for row in D.get('mkt') or []:
        m, n, b, g, gr = row if len(row) == 5 else (row[0], 0, row[1], row[2], {})
        mkt_rows_list.append(
            f'<tr><td><code>{esc(m)}</code></td><td class="n">{n or "—"}</td><td class="n">{fmt(b)}</td>'
            f'<td class="n">{fmt(g)}</td><td class="n">{b / g if g else 0:.2f}</td>'
            + ''.join(f'<td class="n">{fmt(gr[k]) if k in gr else "—"}</td>' for k in ('fin', 'psc', 'metal'))
            + '</tr>'
        )
    mkt_rows_html, mkt_more = cap_rows(mkt_rows_list)
    if D.get('mkt_world'):
        b, g = D['mkt_world']
        mkt_rows_html += (
            f'<tr><td><b>МИР</b></td><td></td><td class="n"><b>{fmt(b)}</b></td><td class="n"><b>{fmt(g)}</b></td>'
            f'<td class="n"><b>{b / g if g else 0:.2f}</b></td><td></td><td></td><td></td></tr>'
        )

    # Errors table
    err_html = ''.join(
        f'<tr><td><code>{esc(f)}</code></td><td>{"<span class=\'badge b-bad\'>Форк</span>" if os.path.basename(f).startswith("ld_") else "<span class=\'badge b-info\'>Ваниль/мод</span>"}</td><td class="n">{n}</td></tr>'
        for f, n in (D.get('err') or [])[:20]
    ) or '<tr><td colspan="3" class="empty">Ошибок скрипта не найдено.</td></tr>'

    # Leak per country table
    leak_list = [
        f'<tr><td>{esc(c)}</td><td class="n">{fmt(d.get("last"))}</td><td class="n">{fmt(d.get("other_pool"))}</td>'
        f'<td class="n">{fmt(d.get("other_tr"))}</td><td class="n">{fmt(d.get("jump"))}</td><td>{esc(d.get("jump_at", ""))}</td></tr>'
        for c, d in (D.get('leak') or {}).items()
    ]
    leak_html, leak_more = cap_rows(leak_list)
    if not leak_html:
        leak_html = '<tr><td colspan="6" class="empty">Нет данных EFJ|other.</td></tr>'

    c_json = json.dumps(D['C'], ensure_ascii=False, separators=(',', ':'))
    if len(c_json) > 400_000:
        packed = json.dumps(pack_country_series(D['C']), ensure_ascii=False, separators=(',', ':'))
        c_z = base64.b64encode(zlib.compress(packed.encode('utf-8'), 9)).decode('ascii')
        c_payload = {}
    else:
        c_z = ''
        c_payload = D['C']

    payload = dict(
        t=t,
        S=S,
        C=c_payload,
        X=D['X'],
        xlist=xlist,
        big=D['big'],
        countries=D['countries'],
        tags=D['tags'],
        quick_tags=QUICK_TAGS,
        end=D['end'],
        fd_last=D['fd_last'],
        bk_last=D['bk_last'],
        br_last=D['br_last'],
        co_top=D['co_top'],
        eff_w=D['eff_w'],
        eff_c=D['eff_c'],
        has_eff=D['has_eff'],
        crises=D['crises'],
        profile=D['profile'],
        mkt_world=D['mkt_world'],
        ops_idx=ops_index(S),
        rate_src_labels=RATE_SRC_LABELS,
        std_labels=STD_LABELS,
    )

    data_json = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    data_z = base64.b64encode(zlib.compress(data_json, 9)).decode('ascii')
    html = f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<style>{CSS}</style>
</head>
<body>
<header class="top">
  <div class="top-in">
    <div class="brand">
      <h1>{esc(title)}</h1>
      <span class="meta">{esc(D["run"])} · {chk["lines"]:,} строк · до {esc(chk["last"])} · стран: {len(D["countries"])}</span>
    </div>
    <div class="controls">
      <div class="search-wrap">
        <input id="ctySearch" type="text" placeholder="Поиск страны или тега (GBR, RUS...)" autocomplete="off">
        <div id="ctyDD" class="dd"></div>
      </div>
      <div id="quickChips" class="chips" role="group" aria-label="Быстрый выбор страны"></div>
      <button type="button" id="themeToggle" class="theme-btn">Тёмная тема</button>
    </div>
  </div>
</header>

<main>
  <!-- BLOCK 1: Traffic light 0/0 + Strictly Separated Diagnostics -->
  <section aria-label="Светофор сверок 0/0">
    <div class="tl-grid">
      <div class="tl-card {"ok" if bk_ok else "bad"}">
        <div class="tl-lbl">Внутренняя сверка · Банки</div>
        <div class="tl-val">{bk_badge}</div>
        <div class="tl-sub">max |diff| = {chk["diff"]:.2f} · max |map_diff| = {chk["mdiff"]:.2f}</div>
      </div>
      <div class="tl-card {"ok" if br_ok else "bad"}">
        <div class="tl-lbl">Внутренняя сверка · Филиалы</div>
        <div class="tl-val">{br_badge}</div>
        <div class="tl-sub">max |host/home_diff| = {chk.get("branch_diff", 0):.4f}</div>
      </div>
      <div class="tl-card {"ok" if met_ok else "bad"}">
        <div class="tl-lbl">Физ. масса золота / серебра</div>
        <div class="tl-val">{met_badge}</div>
        <div class="tl-sub">rest_g = {chk.get("mrest_g", 0):.2f} · rest_s = {chk.get("mrest_s", 0):.2f} · EFQ = {chk["efq"]}</div>
      </div>
      <div class="tl-card {"ok" if err_ok else "bad"}">
        <div class="tl-lbl">Ошибки скриптов форка (ld_*)</div>
        <div class="tl-val">{fe}</div>
        <div class="tl-sub">Всего с Script location: {tot_err} · Банкротств банков: {len(chk["fails"])}</div>
      </div>
    </div>

    <div class="sep-banner">
      <div class="diag-box drift">
        <div class="diag-head">
          <span class="diag-title">Дрейф движка (Δleak_cum) — отдельно от сверок форка</span>
          <span class="badge b-warn">Внешний дрейф движка</span>
        </div>
        <div class="diag-nums" id="driftCountry">{fmt(w_leak)} ({w_leak_pct_gdp} · {w_leak_pct_m2})</div>
        <p class="diag-note">Накопительный остаток денег, создаваемых/теряемых движком Victoria 3 мимо бюджета и наших проводок (с февраля 1836).</p>
      </div>
      <div class="diag-box gap">
        <div class="diag-head">
          <span class="diag-title">Разрыв рыночных ордеров ванили (gap_cum)</span>
          <span class="badge b-info">НЕ потерянные деньги форка</span>
        </div>
        <div class="diag-nums">{fmt(w_gap)}</div>
        <p class="diag-note">Это <code>Σ(sell_orders − buy_orders) × цена</code> ванильного рынка Victoria 3, а НЕ потерянные деньги и НЕ ошибка проводок форка.</p>
      </div>
    </div>
  </section>

  <!-- Navigation Tabs for all 9 blocks -->
  <nav class="tabs" role="tablist">
    <button type="button" class="active" data-tab="checks">1. Сверки и утечки</button>
    <button type="button" data-tab="subjects">2. Субъекты и ВВП</button>
    <button type="button" data-tab="money">3. M0 / M1 / M2 / M3</button>
    <button type="button" data-tab="assets">4. Активы и потоки</button>
    <button type="button" data-tab="rates">5. Ставки и инфляция</button>
    <button type="button" data-tab="exchanges">6. Биржи</button>
    <button type="button" data-tab="crises">7. Кризисы и ваниль</button>
    <button type="button" data-tab="intl">8. Международный контур</button>
    <button type="button" data-tab="perf">9. Скорость и CPU</button>
  </nav>

  <!-- TAB 1: Checks & Leaks -->
  <section id="tab_checks" class="panel active">
    <div class="grid2">
      <div class="card">
        <h3>«Прочее» мира и выкуп уровней</h3>
        <div id="ch_leak_other" class="chart"></div>
      </div>
      <div class="card">
        <h3>Дрейф движка vs разрыв рыночных ордеров ванили</h3>
        <div id="ch_leak_gap" class="chart"></div>
      </div>
    </div>
    <div class="card">
      <h3>Сверка физической массы металла мира (норма = 0)</h3>
      <div id="ch_mrest" class="chart"></div>
    </div>
    <div class="card">
      <h3>Рынки: дрейф движка (Δleak_cum) vs разрыв ордеров ванили (gap_cum)</h3>
      <p class="lead">Доля около 1 означает, что ванильный разрыв ордеров переходит в дрейф движка 1:1; около 0 — не переходит. Группы товаров мода (финансовые, PSC, металл) вынесены отдельно.</p>
      <div class="tw"><table><thead><tr><th>Рынок</th><th class="n">Стран</th><th class="n">Δleak_cum</th><th class="n">gap_cum ванили</th><th class="n">Доля</th><th class="n">Фин. товары</th><th class="n">PSC</th><th class="n">Металл</th></tr></thead><tbody>{mkt_rows_html}</tbody></table></div>
      {mkt_more}
    </div>
    <div class="grid2">
      <div class="card">
        <h3>«Прочее» по странам (топ-15 по модулю)</h3>
        <div class="tw"><table><thead><tr><th>Страна</th><th class="n">К концу</th><th class="n">Пул</th><th class="n">Казна</th><th class="n">Макс. неделя</th><th>Дата</th></tr></thead><tbody>{leak_html}</tbody></table></div>
        {leak_more}
      </div>
      <div class="card">
        <h3>Ошибки скриптов по файлам</h3>
        <div class="tw"><table><thead><tr><th>Файл</th><th>Источник</th><th class="n">Ошибок</th></tr></thead><tbody>{err_html}</tbody></table></div>
      </div>
    </div>
    <div class="card">
      <h3>Сводка по годам{" (этот прогон / база)" if base else ""}</h3>
      <div class="tw"><table><thead><tr><th>Год</th>{"".join(f'<th class="n">{esc(a)}</th>' for a, _, _ in y_cols)}</tr></thead><tbody>{"".join(yr_rows)}</tbody></table></div>
    </div>
  </section>

  <!-- TAB 2: Subjects & GDP -->
  <section id="tab_subjects" class="panel">
    <div class="card">
      <h2 id="subjTitle">Экономика и субъекты</h2>
      <div class="subpills" id="subjPills" style="margin-top:8px">
        <button type="button" class="active" data-subj="all">Обзор (все)</button>
        <button type="button" data-subj="pops">Население (по классам)</button>
        <button type="button" data-subj="companies">Компании</button>
        <button type="button" data-subj="banks">Банки и филиалы</button>
        <button type="button" data-subj="funds">Фонды</button>
        <button type="button" data-subj="treasury">Казна и ЦБ</button>
      </div>
      <div id="subjKpis" class="kpis"></div>
    </div>
    <div id="subjCharts"></div>
    <div class="card" id="subjTables"></div>
  </section>

  <!-- TAB 3: M0 - M3 -->
  <section id="tab_money" class="panel">
    <div class="card">
      <h2 id="mTitle">Денежные агрегаты M0 / M1 / M2 / M3</h2>
      <p class="lead">Доступно для любой страны с моделью через поисковый селектор сверху (без старого ограничения «только топ по ВВП»). Пропуски отображаются разрывами без искажения линий.</p>
      <div id="mKpis" class="kpis"></div>
    </div>
    <div class="grid2">
      <div class="card"><h3>M0 / M1 / M2 / M3</h3><div id="ch_m_agg" class="chart"></div></div>
      <div class="card"><h3>Структура денежной массы</h3><div id="ch_m_struct" class="chart"></div></div>
    </div>
  </section>

  <!-- TAB 4: Assets & Gross Flows EFF| -->
  <section id="tab_assets" class="panel">
    <div class="card">
      <h2 id="assetTitle">Активы, валовые потоки EFF| и частичное резервирование</h2>
      <div class="subpills" id="assetPills">
        <button type="button" class="active" data-asset="gold">Золото</button>
        <button type="button" data-asset="silver">Серебро</button>
        <button type="button" data-asset="notes">Банкноты</button>
        <button type="button" data-asset="dep">Вклады</button>
        <button type="button" data-asset="bond">Облигации</button>
        <button type="button" data-asset="units">Паи фондов</button>
        <button type="button" data-asset="cc">Потребкредит</button>
        <button type="button" data-asset="bc">Дел. кредит</button>
        <button type="button" data-asset="loan">Кредиты ЦБ/фондов</button>
        <button type="button" data-asset="investment">Инвестиции</button>
      </div>
      <p id="effNote" class="lead"></p>
    </div>
    <div class="grid2">
      <div class="card"><h3 id="effFlowsTitle">Валовые месячные потоки EFF| (без взаимогашения знаков)</h3><div id="ch_eff_flows" class="chart"></div></div>
      <div class="card"><h3 id="effSecondTitle">Денежная оценка / Накопленный итог потоков EFF|</h3><div id="ch_eff_money" class="chart"></div></div>
    </div>
    <div class="card" id="effTableCard"></div>
    <div class="grid2">
      <div class="card"><h3>Погашаемые обязательства эмитента (liab_conv) vs Доступный резерв (res_conv)</h3><div id="ch_reserve_conv" class="chart"></div></div>
      <div class="card"><h3>Кубышка населения vs Цель (отдельно от резерва ЦБ)</h3><div id="ch_hoard_sep" class="chart"></div></div>
    </div>
    <div class="grid2">
      <div class="card"><h3>Мировой физический баланс золота (тов/нед)</h3><div id="ch_phys_gold" class="chart"></div></div>
      <div class="card"><h3>Мировой физический баланс серебра (тов/нед)</h3><div id="ch_phys_silver" class="chart"></div></div>
    </div>
    <div class="card"><h3>Исполнение рыночных заказов металла (fill)</h3><div id="ch_metal_fill" class="chart"></div></div>
  </section>

  <!-- TAB 5: Rates & Inflation -->
  <section id="tab_rates" class="panel">
    <div class="card">
      <h2 id="ratesTitle">Ставки, инфляция и курсы</h2>
      <div id="ratesMeta" style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px"></div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>1. Номинальные ставки (Ключевая ЦБ <code>base_rate</code> / Эффективная / Межбанк <code>ib_rate</code>)</h3>
        <div class="subpills" id="ratesMetricPills">
          <button type="button" class="active" data-rmetric="base_rate">Ключевая ЦБ (base_rate)</button>
          <button type="button" data-rmetric="grate">Суверенная (grate)</button>
          <button type="button" data-rmetric="ib_rate">Межбанк (ib_rate)</button>
        </div>
        <div id="ch_rates_nom" class="chart"></div>
        <div id="note_rates_nom" class="note"></div>
      </div>
      <div class="card">
        <h3>2. Инфляция (<code>CPI</code>) и Реальная ставка (<code>r_real</code>)</h3>
        <div id="ch_rates_real" class="chart"></div>
        <div id="note_rates_real" class="note"></div>
      </div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>3. Банковские ставки и спред (<code>lrate</code> vs <code>dep_rate</code>)</h3>
        <div id="ch_rates_banks" class="chart"></div>
        <div id="note_rates_banks" class="note"></div>
      </div>
      <div class="card">
        <h3>4. Курс валюты (<code>fx</code>) и отклонение от паритета</h3>
        <div class="subpills" id="ratesFxPills">
          <button type="button" class="active" data-fxmetric="strength">Курс к паритету (strength)</button>
          <button type="button" data-fxmetric="cover">Покрытие резервами (cover)</button>
        </div>
        <div id="ch_rates_fx" class="chart"></div>
        <div id="note_rates_fx" class="note"></div>
      </div>
    </div>
  </section>

  <!-- TAB 6: Exchanges -->
  <section id="tab_exchanges" class="panel">
    <div class="card">
      <h2>Биржи: обороты, ликвидность, арбитраж и заморозка</h2>
      <div class="subpills" id="xchPills">{x_pills or '<span class="empty">Нет данных бирж</span>'}</div>
    </div>
    <div class="grid2">
      <div class="card"><h3>Обороты по классам и арбитраж фондов</h3><div id="ch_xch_to" class="chart"></div></div>
      <div class="card"><h3>Ликвидность стаканов (bid_vol / ask_vol) и капитализация</h3><div id="ch_xch_liq" class="chart"></div></div>
    </div>
    <div class="card"><h3>Перегрев (heat) и NAV</h3><div id="ch_xch_heat" class="chart"></div></div>
    <div class="card">
      <h3>Сводная таблица бирж (последний месяц, в золоте)</h3>
      <div class="tw"><table><thead><tr><th>Биржа</th><th class="n">Оборот прогона</th><th class="n">Капитализация</th><th class="n">Heat</th><th class="n">NAV</th><th class="n">Bid / Ask vol</th><th class="n">Фонд. арбитраж</th><th>Статус</th><th class="n">Участники (ин.)</th><th class="n">Покупка / Продажа (ЦБ/Б/Н/К)</th></tr></thead><tbody>{x_rows_html or '<tr><td colspan="10" class="empty">Нет данных бирж.</td></tr>'}</tbody></table></div>
      {x_more}
    </div>
  </section>

  <!-- TAB 7: Crises & Vanilla Feedback -->
  <section id="tab_crises" class="panel">
    <div class="card">
      <h2 id="crTitle">Доверие к деньгам, радикалы, паники и шоки</h2>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>1. Доверие к деньгам (<code>trust</code>, шкала <code>0..1</code>)</h3>
        <div id="ch_cr_trust" class="chart"></div>
        <div id="note_cr_trust" class="note"></div>
      </div>
      <div class="card">
        <h3>2. Радикалы (<code>%</code> населения) и паники</h3>
        <div id="ch_cr_rad" class="chart"></div>
        <div id="note_cr_rad" class="note"></div>
      </div>
    </div>
    <div class="card">
      <h3>3. Потери населения (<code>add_pop_wealth</code> по стратам <code>U / M / L</code>) и кредитное сжатие (<code>credit_crunch</code>)</h3>
      <div id="ch_cr_loss" class="chart"></div>
      <div id="note_cr_loss" class="note"></div>
    </div>
    <div class="card">
      <h3>4. Хронология шоков (<code>bank_fail</code>, <code>panic</code>, <code>default</code>, <code>crisis_fx</code>, дневники <code>FORK-40</code>)</h3>
      <div id="crisisSummary" style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px"></div>
      <div class="subpills" id="crisisPills">
        <button type="button" class="active" data-ctype="all">Все события</button>
        <button type="button" data-ctype="bank_fail">Банкротства банков</button>
        <button type="button" data-ctype="panic">Паники</button>
        <button type="button" data-ctype="bank_loss">Потери вкладчиков</button>
        <button type="button" data-ctype="default">Дефолты</button>
        <button type="button" data-ctype="crisis_fx">Валютный кризис</button>
        <button type="button" data-ctype="std_switch">Смены стандарта</button>
        <button type="button" data-ctype="parity">Девальвации</button>
        <button type="button" data-ctype="je">Дневники FORK-40</button>
        <button type="button" data-ctype="rev">Революции</button>
      </div>
      <div class="tw"><table><thead><tr><th>Дата</th><th>Страна</th><th>Тип</th><th class="n">Убыток ЦБ (cb_loss)</th><th>Подробности</th></tr></thead><tbody id="crisisBody"></tbody></table></div>
      <button type="button" id="crisisMore" class="more-btn" hidden></button>
    </div>
  </section>

  <!-- TAB 8: International Contour -->
  <section id="tab_intl" class="panel">
    <div class="grid2">
      <div class="card"><h3>Клиринг мира: металл vs отложенные требования (EFN|WORLD)</h3><div id="ch_clr_world" class="chart"></div></div>
      <div class="card"><h3>Клиринг выбранной страны / мировая торговля</h3><div id="ch_clr_cty" class="chart"></div></div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Валютные союзы (последний срез)</h3>
        <div class="tw"><table><thead><tr><th>Союз</th><th>Роль</th><th>Страна</th><th>Код</th><th>Стандарт</th><th class="n">Паритет</th><th class="n">Покрытие</th><th>Дата</th></tr></thead><tbody>{mu_rows_html}</tbody></table></div>
        {mu_more}
      </div>
      <div class="card">
        <h3>События валютных союзов</h3>
        <div class="tw"><table><thead><tr><th>Дата</th><th>Страна</th><th>Событие</th><th>Детали</th></tr></thead><tbody>{mu_ev_html}</tbody></table></div>
        {mu_ev_more}
      </div>
    </div>
  </section>

  <!-- TAB 9: Performance & CPU Profile -->
  <section id="tab_perf" class="panel">
    <div class="grid2">
      <div class="card">
        <h3>Скорость прогона (реальных секунд на игровой месяц)</h3>
        <div id="ch_spd" class="chart"></div>
      </div>
      <div class="card">
        <h3>Нагрузка по числу объектов модели (НЕ замер CPU!)</h3>
        <p class="lead">Показывает рост числа сущностей (требования, стаканы, сделки, банки) относительно 1-го года. Для реального времени CPU смотрите блок профиля ниже.</p>
        <div id="ch_ops" class="chart"></div>
      </div>
    </div>
    <div class="card">
      <h3>Реальный профиль CPU (<code>--profile profile.csv</code>, с расшифровкой по-русски)</h3>
      <div class="subpills" id="profPills">
        <button type="button" class="active" data-pview="overview">Планировщик (10 подсистем) + Топ-15 форка vs Ваниль</button>
        <button type="button" data-pview="callees">Все Inclusive (callees)</button>
        <button type="button" data-pview="callers">Все Exclusive / Hotspots (callers)</button>
        <button type="button" data-pview="by_file">Суммарно по файлам</button>
      </div>
      <div id="profContainer"></div>
    </div>
    <div class="card">
      <h3>Число объектов по годам (среднее за месяц)</h3>
      <div class="tw"><table><thead><tr><th>Год</th>{"".join(f'<th class="n">{esc(n)}</th>' for _, n in OPS)}</tr></thead><tbody>{"".join(ops_rows)}</tbody></table></div>
    </div>
  </section>
</main>

<script>
let DATA;
const DATA_Z={json.dumps(data_z)};
const DATA_C_Z={json.dumps(c_z)};
{JS}
</script>
</body>
</html>"""

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)
    return out


def save_data(D, path):
    with open(path, 'w', encoding='utf-8') as f:
        for k, v in D.items():
            if k in ('S', 'C', 'X', 'end', 'xend'):
                for k2, v2 in v.items():
                    if k in ('C', 'X'):
                        for k3, v3 in v2.items():
                            f.write(json.dumps({'p': [k, k2, k3], 'v': v3}, ensure_ascii=False, separators=(',', ':')) + '\n')
                    else:
                        f.write(json.dumps({'p': [k, k2], 'v': v2}, ensure_ascii=False, separators=(',', ':')) + '\n')
            else:
                f.write(json.dumps({'p': [k], 'v': v}, ensure_ascii=False, separators=(',', ':')) + '\n')


def load_data(path):
    D = {'S': {}, 'C': {}, 'X': {}, 'end': {}, 'xend': {}}
    with open(path, encoding='utf-8') as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            r = json.loads(ln)
            p = r['p']
            if len(p) == 1:
                D[p[0]] = r['v']
            elif len(p) == 2:
                D[p[0]][p[1]] = r['v']
            else:
                D[p[0]].setdefault(p[1], {})[p[2]] = r['v']
    # Older snapshots stored sovereign yield minus inflation under this key.
    series = D['S']
    series['a.real_w'] = [
        round(loan - inflation, 4) if loan is not None and inflation is not None else None
        for loan, inflation in zip(series.get('a.lrate_w', []), series.get('a.infl_w', []))
    ]
    # Backfill defaults for older saved JSONL files
    D.setdefault('countries', list(D.get('end', {}).keys()))
    D.setdefault('tags', {})
    D.setdefault('fd_last', {})
    D.setdefault('bk_last', {})
    D.setdefault('br_last', [])
    D.setdefault('co_top', {})
    D.setdefault('eff_w', {})
    D.setdefault('eff_c', {})
    D.setdefault('has_eff', False)
    D.setdefault('crises', [])
    D.setdefault('mu_rows', [])
    D.setdefault('mu_events', [])
    D.setdefault('profile', None)
    return D


def main():
    a = sys.argv[1:]

    def opt(name, conv=str, default=None):
        if name in a:
            i = a.index(name)
            v = conv(a[i + 1])
            del a[i:i + 2]
            return v
        return default

    until = opt('--until', float, 9999)
    data_out = opt('--data')
    base = opt('--base')
    title = opt('--title')
    src = opt('--from-data')
    profile_arg = opt('--profile')

    if src:
        D = load_data(src)
        if profile_arg:
            D['profile'] = read_profile_csv(profile_arg)
        out = a[0]
    else:
        run, out = a[0], a[1]
        D = read_run(run, until, profile_arg=profile_arg)
        if data_out:
            save_data(D, data_out)
    B = load_data(base) if base else None
    render(D, out, B, title)
    print(
        f'{out}: {D["chk"]["lines"]} lines to {D["chk"]["last"]}; '
        f'countries {len(D["countries"])}, eff_new={D["has_eff"]}, '
        f'profile={"yes" if D.get("profile") else "no"}, '
        f'errors {sum(n for _, n in D["err"])}'
    )


if __name__ == '__main__':
    main()
