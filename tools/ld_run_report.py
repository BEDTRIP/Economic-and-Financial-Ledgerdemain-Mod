#!/usr/bin/env python3
"""Self-contained historical-economic audit dashboard for the E&F: Ledgerdemain fork.

Usage:
    py tools/ld_run_report.py <run_or_log> <out.html> [--until 1847.12]
                              [--data <out.json>] [--base <data.json>]
                              [--profile <profile.csv>] [--saves <path>]
                              [--audit-jsonl <path>] [--title T]
    py tools/ld_run_report.py --from-data <data.json> <out.html>
                              [--base <data.json>] [--profile <profile.csv>]
                              [--saves <path>] [--audit-jsonl <path>] [--title T]

Features (v2 / Step 2 audit architecture):
- Integrates tools/ld_save_extract.py (--saves <.v3 | saves_dir | save_slice.json>,
  plus auto-discovery of <run_dir>/saves/*.v3) for zero-CPU-overhead ownership,
  construction queues, 4 SME sectors (e1..e4), 4 classes (U/M/L/P), laws, techs, and funds.
- Parses inc_share (EFW|...|all), e_to_g=v1/v2/v3/v4 (EFD|...|xch_month),
  EFU|spread, and EFI bad_* with full backward compatibility for older logs.
- 9 logical tabs: Epoch, Production & Ownership, Population & 4 Classes,
  Exchanges & Funds, Money & Prices, Banks & State, External Contour,
  Crises & Institutions, Checks & CPU.
- Strict < 4,000,000 byte Paseo HTML budget with zlib(9), delta-coded numeric palettes,
  adaptive horizon decimation, and automatic progressive compression fallback.
- Emits machine-readable audit_facts.jsonl (exact pre-quantization facts for blind audit).
"""
from __future__ import annotations

import base64
import copy
import csv
import glob
import hashlib
import json
import math
import statistics
import os
import re
import sys
import zlib
from collections import defaultdict
from datetime import date as _date
from pathlib import Path
from typing import Any

if __package__:
    from .ld_audit_facts import ACCOUNT_KEYS, account_facts, book_status
else:
    from ld_audit_facts import ACCOUNT_KEYS, account_facts, book_status

MAX_HTML_BYTES = 4_000_000
TARGET_HTML_BYTES = 3_950_000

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


ALL_KEYS = (
    'gdp', 'm2', 'price', 'cover', 'cb', 'pool', 'pool_gross', 'pool_net', 'pool_constr',
    'treasury', 'debt', 'credit', 'bonds_abroad', 'inc', 'exp', 'savings', 'deposits', 'loans', 'bkcap',
    'popm', 'popm_share', 'popm_target', 'popm_cb', 'popm_bank', 'bankm', 'cbm', 'trm',
    'radical', 'loyalist', 'trust', 'marg', 'panic', 'cash_want', 'sol', 'literacy', 'legit',
    'govlv', 'privlv', 'comp_dep', 'grate', 'r_game', 'r_yield', 'r_load', 'gload', 'rlimit',
    'leak_cum', 'gap_cum', 'base_rate', 'ib_rate', 'rate_src', 'std', 'liab_conv', 'res_conv',
    'inc_share', 'land_due', 'land_paid',
) + ACCOUNT_KEYS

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
    ('o.policy', 'решения и операции государства'),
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
    'ld_sector_shares': ('Форк', '2-й эшелон акций: 4 секторных индекса МСБ и акционирование'),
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
    'ld_holder_losses': ('Форк', 'Перенос финансовых потерь в add_pop_wealth по 4 стратам'),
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
    ('ld_scheduler.txt', '205'): ('zz_ef_sched_monthly', 'Форк', 'Месячные шаги стран (денежная модель, банки, ставки ЦБ, капитализация)'),
    ('ld_scheduler.txt', '284'): ('zz_ef_sched_monthly', 'Форк', 'Месячные шаги стран (определение zz_ef_sched_monthly)'),
    ('ld_scheduler.txt', '296'): ('zz_ef_world_week_close', 'Форк', 'Мировое закрытие недели (корень)'),
    ('ld_scheduler.txt', '298'): ('ld_sched_world', 'Форк', 'Мировое закрытие недели: открытие мирового окна (EFG) и мировые агрегаты'),
    ('ld_scheduler.txt', '302'): ('ld_sched_clearing_settle', 'Форк', 'Мировое закрытие недели: клиринг и расчёт международных позиций'),
    ('ld_scheduler.txt', '309'): ('ld_sched_exchange_close', 'Форк', 'Мировое закрытие недели: закрытие стаканов бирж и мировой лог'),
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
    ('ld_sched_clearing_settle', [('ld_scheduler.txt', '302'), ('ld_scheduler.txt', '227'), ('ld_scheduler.txt', '228'), ('ld_scheduler.txt', '230')],
     'Мировое закрытие недели: клиринг и расчёт международных позиций'),
    ('ld_sched_exchange_close', [('ld_scheduler.txt', '309'), ('ld_scheduler.txt', '232'), ('ld_scheduler.txt', '235'), ('ld_scheduler.txt', '236'), ('ld_scheduler.txt', '237')],
     'Мировое закрытие недели: закрытие и очистка стаканов бирж'),
    ('ld_sched_world', [('ld_scheduler.txt', '298'), ('ld_scheduler.txt', '296'), ('ld_scheduler.txt', '226'), ('ld_scheduler.txt', '231')],
     'Мировое закрытие: мировое окно EFG, валютные союзы, биржи и фонды'),
    ('zz_ef_sched_monthly', [('ld_scheduler.txt', '205'), ('ld_scheduler.txt', '194'), ('ld_scheduler.txt', '186'), ('ld_scheduler.txt', '284')],
     'Месячные шаги стран (денежная модель, банки, ставки ЦБ, капитализация)'),
]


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


def parse_save_date_t(date_str):
    if not date_str:
        return 0.0
    parts = str(date_str).split('.')
    try:
        y = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 1
        d = int(parts[2]) if len(parts) > 2 else 1
        return round(y + (m - 1) / 12.0 + (d - 1) / 365.25, 3)
    except (ValueError, IndexError):
        return 0.0


def parse_kv(parts):
    """Parse both legacy 'key value' and commit-95791243+ 'key=value' tokens."""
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
        os.path.join(run_dir, 'full_10yr', 'eflog.txt'),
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


def resolve_optional_path(run_dir, explicit):
    if not explicit:
        return None
    if os.path.exists(explicit):
        return os.path.abspath(explicit)
    if run_dir:
        cand = os.path.join(run_dir, explicit)
        if os.path.exists(cand):
            return os.path.abspath(cand)
        parent = os.path.dirname(run_dir)
        cand2 = os.path.join(parent, explicit)
        if os.path.exists(cand2):
            return os.path.abspath(cand2)
    return None


def find_profile_csv(run_dir, explicit=None):
    if explicit:
        p = resolve_optional_path(run_dir, explicit)
        return p if (p and os.path.isfile(p)) else None
    candidates = [
        os.path.join(run_dir, 'profile.csv'),
        os.path.join(run_dir, 'profile_after', 'profile.csv'),
        os.path.join(run_dir, 'profile', 'profile.csv'),
        *sorted(glob.glob(os.path.join(run_dir, 'profile_[0-9]*', 'profile.csv')), reverse=True),
        os.path.join(os.path.dirname(run_dir), 'profile.csv'),
        os.path.join(os.path.dirname(run_dir), 'profile_after', 'profile.csv'),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def find_saves_source(run_dir, explicit=None):
    """Resolve --saves <.v3 | dir | json>, or auto-discover <run_dir>/saves/*.v3."""
    if explicit:
        p = resolve_optional_path(run_dir, explicit)
        if not p:
            raise FileNotFoundError(f'Указанный путь --saves не найден: {explicit}')
        return p
    if not run_dir:
        return None
    saves_dir = os.path.join(run_dir, 'saves')
    if os.path.isdir(saves_dir) and glob.glob(os.path.join(saves_dir, '*.v3')):
        return saves_dir
    return None


def load_raw_saves(saves_path):
    """Load one or more save slices from a .v3 file, directory of *.v3, or pre-extracted JSON."""
    if not saves_path:
        return []
    p = Path(saves_path)
    if p.is_file() and p.suffix.lower() == '.json':
        with open(p, encoding='utf-8') as f:
            obj = json.load(f)
        if isinstance(obj, dict) and 'saves' in obj and isinstance(obj['saves'], list):
            return obj['saves']
        if isinstance(obj, dict) and 'meta' in obj:
            return [obj]
        return []

    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import ld_save_extract

    res = ld_save_extract.extract_saves(p)
    if isinstance(res, dict) and 'saves' in res:
        return res['saves']
    if isinstance(res, dict) and 'meta' in res:
        return [res]
    return []


def save_diff_start_end(first, last):
    """Rank both endpoints independently and retain both observations for the union."""
    def snapshot(sl):
        meta = sl['meta']
        pops = sl['pops']
        laws = sl['laws_and_tech']
        rail = sl['railway_levels']
        sectors = sl['sectors']['world']
        world = dict(gdp=meta['world_gdp'], railway_levels=rail['world'],
                     levels={k: sectors.get(k, {}).get('levels', 0)
                             for k in ('e1', 'e2', 'e3', 'e4', 'subsistence', 'unknown')},
                     **pops['world'], **laws['world'])
        rows = {}
        for tag, gdp in sl['gdp_by_country'].items():
            pop = pops['by_country'].get(tag, {})
            rows[tag] = dict(gdp=gdp, population=pop.get('total_pop'), literacy=pop.get('literacy'),
                             literacy_workforce=pop.get('literacy_workforce'),
                             railway_levels=rail['by_country'][tag],
                             **laws['by_country'].get(tag, {}))
        top = {}
        for key in ('gdp', 'population', 'literacy', 'railway_levels', 'acquired_techs_count'):
            eligible = (tag for tag, row in rows.items() if row.get(key) is not None)
            top[key] = sorted(eligible, key=lambda tag: (-rows[tag][key], tag))[:10]
        return dict(date=meta['game_date'], world=world, top10=top, countries=rows)

    start, end = snapshot(first), snapshot(last)
    tags = sorted({tag for side in (start, end) for ranking in side['top10'].values() for tag in ranking})
    for side in (start, end):
        side['countries'] = {tag: side['countries'].get(tag) for tag in tags}
    return dict(start=start, end=end, literacy='num_literate / total_pop',
                literacy_workforce='num_literate / workforce', railway_levels='railways unlock')


ECONOMIC_GROUPS = {
    'law_traditionalism', 'law_agrarianism', 'law_interventionism', 'law_laissez_faire',
    'law_command_economy', 'law_cooperative_ownership',
}


def policy_matrix(sl, logs):
    """Independent breakdowns. Match only unambiguous tags on the exact save day."""
    snapshot = logs.get(sl['meta'].get('game_date'), {})
    groups = {key: defaultdict(list) for key in ('economic_law', 'currency_standard', 'literacy')}
    for tag, gdp in sl.get('gdp_by_country', {}).items():
        laws = sl['laws_and_tech']['by_country'].get(tag, {})
        econ = next((k for k in laws.get('economic_laws', []) if k in ECONOMIC_GROUPS), 'other')
        std = next((k for k in laws.get('monetary_laws', []) if k.endswith('_standard')), 'unknown')
        pop = sl['pops']['by_country'].get(tag, {})
        lit = pop.get('literacy_workforce')
        band = ('unknown' if lit is None else '<20%' if lit < .20 else '20–45%' if lit < .45
                else '45–70%' if lit < .70 else '>=70%')
        own = sl['ownership']['by_country'].get(tag, {}).get('all', {})
        row = dict(gdp=gdp, pc=gdp / pop['total_pop'] if gdp is not None and pop.get('total_pop') else None, lit=lit,
                   levels=own.get('total', 0), fd=own.get('financial_district', 0) + own.get('company', 0),
                   rail=sl['railway_levels']['by_country'].get(tag, 0), log=snapshot.get(tag))
        groups['economic_law'][econ].append(row)
        groups['currency_standard'][std].append(row)
        groups['literacy'][band].append(row)

    def summarize(rows):
        pc = [r['pc'] for r in rows if r['pc'] is not None]
        lit = [r['lit'] for r in rows if r['lit'] is not None]
        matched = [r['log'] for r in rows if r['log']]

        def total(key):
            return sum(r[key] or 0 for r in rows)

        def logged(key):
            values = [r[key] for r in matched if key in r]
            return sum(values) if values else None

        def paired(a, b):
            pairs = [r for r in matched if a in r and b in r]
            return ratio(sum(r[a] for r in pairs), sum(r[b] for r in pairs))

        return dict(countries=len(rows), gdp=round(total('gdp'), 5),
                    gdp_pc_mean=r4(statistics.mean(pc)) if pc else None,
                    gdp_pc_median=r4(statistics.median(pc)) if pc else None,
                    fd_company_pct=ratio(total('fd'), total('levels')), railway_levels=total('rail'),
                    literacy_mean_pct=r4(100 * statistics.mean(lit)) if lit else None,
                    log_countries=len(matched), m2_gdp_pct=paired('m2', 'gdp'),
                    ld_pct=paired('loans', 'deposits'), fund_units=logged('units'), shares=logged('shares'))

    return {axis: {key: summarize(rows) for key, rows in buckets.items()} for axis, buckets in groups.items()}


def pop_fund_value(data):
    """Value each population position at its own fund NAV."""
    total = 0.0
    for f in data.get('funds', []):
        pu = f.get('pop_units', 0)
        units = pu + f.get('bank_units', 0)
        if units > 0:
            total += max(0, f.get('equity', 0)) * pu / units
    return total


def build_saves_model(raw_slices, tag_to_name, cohort_names, logs=None):
    """Normalize 1..N save slices into a compact, UI- & auditor-ready structure."""
    if not raw_slices:
        return None

    # Deduplicate by game_date (keep latest file per date) and sort chronologically
    by_dt = {}
    for sl in raw_slices:
        dt = (sl.get('meta') or {}).get('game_date') or ''
        by_dt[dt] = sl
    slices = [by_dt[k] for k in sorted(by_dt, key=lambda d: parse_save_date_t(d))]
    if not slices:
        return None

    dates = [(s.get('meta') or {}).get('game_date') or '?' for s in slices]
    t_arr = [parse_save_date_t(d) for d in dates]
    n_sl = len(slices)

    own_cats = ('manor_house', 'financial_district', 'company', 'state', 'self_owned', 'other_building', 'total')
    sub_cats = ('manor_house', 'self_owned', 'state', 'other_building', 'total')
    q_owners = ('manor_house', 'financial_district', 'company', 'state', 'other')
    sec_keys = ('e1', 'e2', 'e3', 'e4')
    cls_keys = ('U', 'M', 'L', 'P')

    reconciliation = []
    fc_budget = []
    w_own_all = {k: [] for k in own_cats}
    w_own_sme = {k: [] for k in own_cats}
    w_own_sub = {k: [] for k in sub_cats}
    w_own_excl = []
    w_own_med = {k: [] for k in ('manor_house', 'financial_district', 'company', 'state', 'self_owned')}
    w_const = {
        'private_count': [], 'government_count': [], 'total_count': [],
        'total_left': [], 'total_speed': [],
        'by_owner_cnt': {k: [] for k in q_owners},
        'by_owner_spd': {k: [] for k in q_owners},
    }
    w_sec = {k: {'levels': [], 'active': [], 'profit': [], 'div': [], 'sales': []} for k in sec_keys}
    w_sec_extra = {k: [] for k in ('subsistence', 'owner_buildings', 'other')}
    w_pops_tot = []
    w_pops = {c: {'pop': [], 'share': [], 'w_mean': [], 'w_med': [], 'sol': [], 'lit': []} for c in cls_keys}
    w_techs = defaultdict(lambda: [0] * n_sl)
    w_laws = defaultdict(lambda: [0] * n_sl)
    w_funds = {
        'early_share': [], 'pop_value': [], 'fund_count': [], 'stress_funds': [], 'company_count': [],
        'equity': [], 'debt': [], 'cash': [], 'bank_units': [], 'pop_units': [],
    }

    # Resolve tag -> eflog country name
    def resolve_cname(tag):
        return tag_to_name.get(tag, tag)

    # Identify cohort tags
    cohort_set = set(cohort_names or [])
    key_law_prefixes = (
        'law_traditionalism', 'law_agrarianism', 'law_interventionism', 'law_laissez_faire',
        'law_command_economy', 'law_cooperative_ownership', 'law_industry_banned', 'law_extraction_economy',
        'law_serfdom', 'law_tenant_farmers', 'law_homesteading', 'law_commercialized_agriculture',
        'law_collectivized_agriculture', 'law_gold_standard', 'law_silver_standard',
        'law_bimetallism_standard', 'law_fiat_standard', 'law_gold_exchange_standard',
        'law_ld_cb_none', 'law_ld_cb_private', 'law_ld_cb_state', 'law_ld_cb_foreign',
        'ld_cb_none', 'ld_cb_private', 'ld_cb_state', 'ld_cb_foreign',
    )

    for si, sl in enumerate(slices):
        meta = sl.get('meta') or {}
        own = sl.get('ownership') or {}
        rec = own.get('reconciliation') or {}
        fc_budget.append(sl.get('fc_budget_summary'))
        reconciliation.append({
            **{k: v for k, v in rec.items() if k.startswith('orphan_')},
            'orphan_details': own.get('orphan_details'),
            'date': dates[si],
            't': t_arr[si],
            'total_building_levels': rec.get('total_building_levels', 0),
            'total_ownership_levels': rec.get('total_ownership_levels', 0),
            'diff': rec.get('diff', 0),
            'mismatch_buildings': rec.get('mismatch_buildings', 0),
            **{k: rec[k] for k in ('missing_target_buildings', 'missing_target_levels', 'missing_owner_levels',
                                   'matched_diff', 'matched_mismatch_buildings') if k in rec},
            'alive_countries': meta.get('alive_countries', 0),
            'world_gdp': meta.get('world_gdp', 0),
        })
        ow = own.get('world') or {}
        oa = ow.get('all_levels') or {}
        osme = ow.get('sme_sectors_levels') or {}
        osub = (ow.get('by_sector') or {}).get('subsistence') or {}
        omed = ow.get('country_medians_sme') or {}
        for k in own_cats:
            w_own_all[k].append(oa.get(k, 0))
            w_own_sme[k].append(osme.get(k, 0))
        for k in sub_cats:
            w_own_sub[k].append(osub.get(k, 0))
        w_own_excl.append(ow.get('excluded_non_sme_levels', 0))
        for k in w_own_med:
            w_own_med[k].append(omed.get(k))

        cw = (sl.get('construction') or {}).get('world') or {}
        w_const['private_count'].append(cw.get('private_count', 0))
        w_const['government_count'].append(cw.get('government_count', 0))
        w_const['total_count'].append(cw.get('total_count', 0))
        w_const['total_left'].append(round(cw.get('total_construction_left', 0), 1))
        w_const['total_speed'].append(round(cw.get('total_speed', 0), 1))
        c_own = cw.get('by_owner_kind') or {}
        for k in q_owners:
            w_const['by_owner_cnt'][k].append((c_own.get(k) or {}).get('count', 0))
            w_const['by_owner_spd'][k].append(round((c_own.get(k) or {}).get('speed', 0), 1))

        sw = (sl.get('sectors') or {}).get('world') or {}
        for k in sec_keys:
            sd = sw.get(k) or {}
            w_sec[k]['levels'].append(sd.get('levels', 0))
            w_sec[k]['active'].append(sd.get('active_levels', 0))
            w_sec[k]['profit'].append(round(sd.get('profit_after_reserves', 0), 1))
            w_sec[k]['div'].append(round(sd.get('dividends', 0), 1))
            w_sec[k]['sales'].append(round(sd.get('goods_sales', 0), 1))
        for k in w_sec_extra:
            w_sec_extra[k].append((sw.get(k) or {}).get('levels', 0))

        pw = (sl.get('pops') or {}).get('world') or {}
        w_pops_tot.append(pw.get('total_pop', 0))
        pcls = pw.get('classes') or {}
        for c in cls_keys:
            cd = pcls.get(c) or {}
            w_pops[c]['pop'].append(cd.get('pop', 0))
            w_pops[c]['share'].append(cd.get('share', 0))
            w_pops[c]['w_mean'].append(cd.get('wealth_mean'))
            w_pops[c]['w_med'].append(cd.get('wealth_median'))
            w_pops[c]['sol'].append(cd.get('sol_mean'))
            w_pops[c]['lit'].append(cd.get('literacy'))

        ltw = (sl.get('laws_and_tech') or {}).get('world') or {}
        for tk, cnt in (ltw.get('key_tech_counts') or {}).items():
            w_techs[tk][si] = cnt
        for lk, cnt in (ltw.get('active_law_counts') or {}).items():
            if lk in key_law_prefixes:
                w_laws[lk][si] = cnt

        fcw = (sl.get('funds_and_companies') or {}).get('world') or {}
        tech = sl.get('laws_and_tech') or {}
        countries = tech.get('by_country') or {}
        holders = (sl.get('funds_and_companies') or {}).get('by_country') or {}
        pop_values = {tag: pop_fund_value(data) for tag, data in holders.items()}
        early = sum(v for tag, v in pop_values.items()
                    if tag in countries and 'mutual_funds' not in countries[tag].get('key_techs', ['mutual_funds']))
        total_value = sum(pop_values.values())
        w_funds['pop_value'].append(total_value)
        none_researched = (ltw.get('key_tech_counts') or {}).get('mutual_funds') == 0
        w_funds['early_share'].append(1 if none_researched else early / total_value if total_value else 0)
        w_funds['fund_count'].append(fcw.get('fund_count', 0))
        w_funds['stress_funds'].append(fcw.get('stress_funds', 0))
        w_funds['company_count'].append(fcw.get('company_count', 0))
        w_funds['equity'].append(round(fcw.get('total_equity', 0), 1))
        w_funds['debt'].append(round(fcw.get('total_debt', 0), 1))
        w_funds['cash'].append(round(fcw.get('total_cash', 0), 1))
        w_funds['bank_units'].append(round(fcw.get('total_bank_units', 0), 1))
        w_funds['pop_units'].append(round(fcw.get('total_pop_units', 0), 1))

    # Build per-country latest snapshot for ALL countries + full series for cohort countries
    last_sl = slices[-1]
    all_tags = sorted(
        set((last_sl.get('ownership') or {}).get('by_country') or {})
        | set((last_sl.get('pops') or {}).get('by_country') or {})
        | set((last_sl.get('sectors') or {}).get('by_country') or {})
        | set((last_sl.get('laws_and_tech') or {}).get('by_country') or {})
    )

    def _pack_country_snap(sl, tag):
        ob = ((sl.get('ownership') or {}).get('by_country') or {}).get(tag) or {}
        cb = ((sl.get('construction') or {}).get('by_country') or {}).get(tag) or {}
        sb = ((sl.get('sectors') or {}).get('by_country') or {}).get(tag) or {}
        pb = ((sl.get('pops') or {}).get('by_country') or {}).get(tag) or {}
        lb = ((sl.get('laws_and_tech') or {}).get('by_country') or {}).get(tag) or {}
        fb = ((sl.get('funds_and_companies') or {}).get('by_country') or {}).get(tag) or {}

        s_bldg = sb.get('buildings') or {}
        sec_out = {}
        for sk in sec_keys:
            if sk in s_bldg:
                sd = s_bldg[sk]
                sec_out[sk] = {
                    'lv': sd.get('levels', 0),
                    'act': sd.get('active_levels', 0),
                    'prof': round(sd.get('profit_after_reserves', 0), 1),
                    'div': round(sd.get('dividends', 0), 1),
                }
        mv = sb.get('mod_vars') or {}
        p_cls = pb.get('classes') or {}
        pops_out = {'tot': pb.get('total_pop', 0)}
        for c in cls_keys:
            cd = p_cls.get(c) or {}
            pops_out[c] = {
                'pop': cd.get('pop', 0),
                'sh': cd.get('share', 0),
                'wm': cd.get('wealth_mean'),
                'wmd': cd.get('wealth_median'),
                'sol': cd.get('sol_mean'),
                'lit': cd.get('literacy'),
            }
        if pb.get('mod_cl_vars'):
            pops_out['cl'] = pb['mod_cl_vars']

        f_list = []
        for f in fb.get('funds') or []:
            fr = {
                'st': f.get('style', ''),
                'nav': f.get('nav'),
                'eq': f.get('equity', 0),
                'dbt': f.get('debt', 0),
                'csh': f.get('cash', 0),
                'bu': f.get('bank_units', 0),
                'pu': f.get('pop_units', 0),
                'd2e': f.get('debt_to_equity'),
                'str': 1 if f.get('stress') else 0,
            }
            for rqk in ('b', 'm', 'e1', 'e2', 'e3', 'e4'):
                if f'rq_{rqk}' in f:
                    fr[f'rq_{rqk}'] = f[f'rq_{rqk}']
            f_list.append(fr)

        out = {'tag': tag}
        if ob:
            out['own_sme'] = ob.get('sme_sectors_levels') or ob.get('sme') or {}
            out['own_all'] = ob.get('all_levels') or ob.get('all') or {}
            if ob.get('foreign_owned_sme_levels'):
                out['own_for'] = ob.get('foreign_owned_sme_levels')
        if cb:
            out['const'] = {
                'priv': cb.get('private_count', 0),
                'gov': cb.get('government_count', 0),
                'left': cb.get('construction_left', 0),
                'spd': cb.get('speed', 0),
                'by_own': {k: v.get('count', 0) for k, v in (cb.get('by_owner_kind') or {}).items()},
            }
        if sec_out or mv:
            out['sec'] = sec_out
            if mv:
                out['mv'] = mv
        if pb:
            out['pops'] = pops_out
        if lb:
            out['laws'] = {
                'econ': lb.get('economic_laws') or [],
                'land': lb.get('land_laws') or [],
                'mon': lb.get('monetary_laws') or [],
                'techs': lb.get('key_techs') or [],
                'ntech': lb.get('acquired_techs_count', 0),
            }
        if f_list or fb.get('companies'):
            out['funds'] = f_list
            out['nco'] = len(fb.get('companies') or [])
        return out

    by_country_latest = {}
    by_country_series = {}
    tag_index = {}

    for tag in all_tags:
        cname = resolve_cname(tag)
        tag_index[tag] = cname
        snap = _pack_country_snap(last_sl, tag)
        by_country_latest[cname] = snap
        # Keep endpoints even for countries outside the monthly chart cohort.
        observed = [i for i, sl in enumerate(slices)
                    if ((sl.get('pops') or {}).get('by_country') or {}).get(tag, {}).get('total_pop')]
        if observed:
            lo, hi = observed[0], observed[-1]
            snap['pop_range'] = [lo, hi]
            if hi != n_sl - 1:
                snap['pops'] = _pack_country_snap(slices[hi], tag)['pops']
            if lo != hi:
                snap['pop_first'] = _pack_country_snap(slices[lo], tag)['pops']

        # Keep full time series for cohort countries when multiple saves exist
        if n_sl > 1 and (cname in cohort_set or tag in QUICK_TAGS):
            cs = {
                'own_sme': {k: [] for k in ('manor_house', 'financial_district', 'company', 'state', 'self_owned', 'total')},
                'const_priv': [], 'const_gov': [], 'const_spd': [],
                'sec_lv': {k: [] for k in sec_keys},
                'sec_px': {k: [] for k in sec_keys},
                'pop_sh': {c: [] for c in cls_keys},
                'pop_sol': {c: [] for c in cls_keys},
                'pop_wm': {c: [] for c in cls_keys},
                'pop_lit': {c: [] for c in cls_keys},
                'mutual': [], 'ntech': [], 'fund_value': [],
            }
            for sl in slices:
                fd = ((sl.get('funds_and_companies') or {}).get('by_country') or {}).get(tag) or {}
                cs['fund_value'].append(pop_fund_value(fd))
                ob_c = ((sl.get('ownership') or {}).get('by_country') or {}).get(tag) or {}
                ob = ob_c.get('sme_sectors_levels') or ob_c.get('sme') or {}
                for k in cs['own_sme']:
                    cs['own_sme'][k].append(ob.get(k, 0))
                cb = ((sl.get('construction') or {}).get('by_country') or {}).get(tag) or {}
                cs['const_priv'].append(cb.get('private_count', 0))
                cs['const_gov'].append(cb.get('government_count', 0))
                cs['const_spd'].append(cb.get('speed', 0))
                sb = ((sl.get('sectors') or {}).get('by_country') or {}).get(tag) or {}
                s_b = sb.get('buildings') or {}
                s_mv = sb.get('mod_vars') or {}
                for si_k, sk in enumerate(sec_keys, 1):
                    cs['sec_lv'][sk].append((s_b.get(sk) or {}).get('levels', 0))
                    cs['sec_px'][sk].append(s_mv.get(f'zz_ef_sec_px_e{si_k}'))
                p_c = (((sl.get('pops') or {}).get('by_country') or {}).get(tag) or {}).get('classes') or {}
                for c in cls_keys:
                    cd = p_c.get(c) or {}
                    cs['pop_sh'][c].append(cd.get('share', 0))
                    cs['pop_sol'][c].append(cd.get('sol_mean'))
                    cs['pop_wm'][c].append(cd.get('wealth_mean'))
                    cs['pop_lit'][c].append(cd.get('literacy'))
                lb = ((sl.get('laws_and_tech') or {}).get('by_country') or {}).get(tag) or {}
                cs['mutual'].append(int('mutual_funds' in lb['key_techs']) if 'key_techs' in lb else None)
                cs['ntech'].append(lb.get('acquired_techs_count', 0))
            by_country_series[cname] = cs

    return {
        'audit_slices': [(sl.get('tech_progress'), policy_matrix(sl, logs or {}) if sl.get('gdp_by_country') else None)
                         for sl in slices],
        'save_diff_start_end': (save_diff_start_end(slices[0], slices[-1])
                                if all('gdp_by_country' in s for s in (slices[0], slices[-1])) else None),
        'count': n_sl,
        'dates': dates,
        't': t_arr,
        'reconciliation': reconciliation, 'fc_budget': fc_budget,
        'world': {
            'own_all': w_own_all,
            'own_sme': w_own_sme,
            'own_sub': w_own_sub,
            'own_excl': w_own_excl,
            'own_med': w_own_med,
            'const': w_const,
            'sectors': w_sec,
            'sectors_extra': w_sec_extra,
            'pops_tot': w_pops_tot,
            'pops': w_pops,
            'techs': dict(w_techs),
            'laws': dict(w_laws),
            'funds': w_funds,
        },
        'latest': by_country_latest,
        'series': by_country_series,
        'tag_index': tag_index,
    }


def _resolve_scheduler_lines():
    """Dynamically resolve line numbers in ld_scheduler_on_actions.txt and ld_scheduler.txt."""
    line_desc = dict(PROFILE_LINE_DESC)
    sub_spec = [list(x) for x in SCHED_SUBSYSTEM_SPEC]
    meta = {
        'sched_day_lines': {'38'},
        'world_block_start': 280,
        'world_block_end': 300,
        'world_stmts': [],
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
    if stem.startswith(('ycom_', '00_', '01_', '02_', '03_')):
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
                    raw_incl_ms = (row.get('incl_ms_per_tick') or '').strip() if ticks else ''
                    raw_excl_ms = (row.get('excl_ms_per_tick') or '').strip() if ticks else ''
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
                    'shot': shot, 'ticks': ticks,
                    'section': section,
                    'kind': (row.get('kind') or '').strip(),
                    'name': item_name,
                    'file': fname,
                    'line': line,
                    'incl_s': incl_s,
                    'excl_s': excl_s,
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

    # Drill-down shots share the root capture and often omit its tick count.
    if not meta['ticks']:
        days = max((r['calls'] for r in raw_rows if r['name'] == 'zz_ef_sched_day' or
                    (r['file'] == 'ld_scheduler_on_actions.txt' and r['line'] in dyn_meta['sched_day_lines'])),
                   default=0)
        if days:
            meta.update(ticks=days * 4, ticks_estimated=True)
    for row in raw_rows:
        if not row['ticks']:
            for field in ('incl', 'excl'):
                row[field + '_ms'] = (round(row[field + '_s'] * 1000 / meta['ticks'], 4)
                                      if meta['ticks'] else 0)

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

    total_root_ms = sum(r['incl_ms'] for r in root_base) or 1.0
    fork_root_ms = sum(r['incl_ms'] for r in root_base if r['cat'] == 'Форк')
    psc_root_ms = sum(r['incl_ms'] for r in root_base if r['cat'] == 'PSC')
    vanilla_root_ms = sum(r['incl_ms'] for r in root_base if r['cat'] not in ('Форк', 'PSC'))
    total_excl_ms = sum(r['excl_ms'] for r in callers) or 1.0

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

    sched_subsystems = []
    for sub_name, loc_list, sub_desc in dyn_sub_spec:
        matched = None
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
            'captured': matched is not None,
            'incl_ms': round(incl_v, 4),
            'excl_ms': round(excl_v, 4),
            'calls': calls_v,
            'pct_sched': round(100.0 * incl_v / sched_root_ms, 1) if sched_root_ms > 0 else 0.0,
            'pct_root': round(100.0 * incl_v / total_root_ms, 1) if total_root_ms > 0 else 0.0,
        })
    sched_subsystems.sort(key=lambda r: -r['incl_ms'])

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

    vanilla_top5_excl = [dict(r) for r in callers if r['cat'] not in ('Форк', 'PSC') and r['excl_ms'] > 0][:5]
    vanilla_top5_incl = []
    for r in root_base:
        if r['cat'] not in ('Форк', 'PSC') and r['incl_ms'] > 0:
            item = dict(r)
            item['pct'] = round(100.0 * r['incl_ms'] / total_root_ms, 1)
            vanilla_top5_incl.append(item)
            if len(vanilla_top5_incl) >= 5:
                break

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


ERROR_PATH = re.compile(
    r"\b((?:common|events|gui|localization|gfx|map_data|history)/[^\s:\"'()]+?\.(?:txt|gui|yml|asset|settings))\b",
    re.I,
)


def fork_error(path):
    relative = Path(path)
    if relative.anchor or '..' in relative.parts:
        return False
    return relative.name.startswith('ld_') or (Path(__file__).resolve().parents[1] / relative).is_file()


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
            data = Path(p).read_bytes()
        except OSError:
            continue
        # errparts mirrors rotated logs. Identical messages within a
        # second are separate engine errors, so deduplicate whole files.
        digest = hashlib.sha256(data).digest()
        if digest in seen:
            continue
        seen.add(digest)
        game = os.path.basename(p).startswith('game')
        for blk in data.decode('utf-8-sig', errors='replace').split('\n['):
            if game and not re.search(r'Script location:|Div/0 near|error|failed|invalid', blk, re.I):
                continue
            blk = blk.replace('\\', '/')
            # Attribute a stack once, preferring the explicit script location.
            location = blk.partition('Script location:')[2]
            m = ERROR_PATH.search(location or blk)
            if m:
                cnt[m.group(1)] += 1
    return sorted(cnt.items(), key=lambda x: -x[1])


def country_aliases(log_path, lim):
    """Resolve names before accumulating any country, exchange or fund series."""
    first, last = {}, {}
    tags = defaultdict(set)
    with open(log_path, encoding='utf-8', errors='replace') as lines:
        for line in lines:
            if '|all|' not in line or 'EFW|' not in line:
                continue
            parts = line.split('EFW|', 1)[1].split('|')
            if len(parts) < 4 or parts[2] != 'all':
                continue
            month = ym(parts[0])
            if not month or month > lim:
                continue
            name = parts[1]
            values, fields = parse_kv(parts[3:])
            if fields.get('tag'):
                tags[name].add(fields['tag'])
            point = (month[0] * 12 + month[1], values.get('gdp', 0), fields.get('capital'))
            first.setdefault(name, point)
            last[name] = point

    def stems(name):
        return {w.lower()[:5] for w in re.findall(r'[А-Яа-яЁёA-Za-z]{5,}', name)} - GENERIC

    # Revolts can share the main tag and disappear on the same date.
    # Prefer the established country over a later parallel claimant.
    def confidence(old, new):
        end, before, cap = last[old]
        begin, after, capital = first[new]
        if begin != end + 1 or len(tags[old]) > 1 or len(tags[new]) > 1:
            return 0
        if tags[old] and tags[old] == tags[new]:
            earlier = any(tags[p] == tags[old] and first[p][0] < first[old][0] <= last[p][0]
                          for p in first)
            return 0 if earlier else 2
        # A tag change requires comparable GDP and independent evidence.
        if before > 0 and 0.8 <= after / before <= 1.25:
            if (cap and cap == capital) or stems(old) & stems(new):
                return 1
        return 0

    # Accept only unique mutual matches, preferring a stable tag.
    chains = {}
    for score in (2, 1):
        edges = [(a, b) for a in last for b in first
                 if a not in chains and b not in chains.values() and confidence(a, b) == score]
        for a, b in edges:
            if sum(x == a or y == b for x, y in edges) == 1:
                chains[a] = b
    aliases = {}
    for root in chains.keys() - set(chains.values()):
        names = [root]
        while names[-1] in chains:
            names.append(chains[names[-1]])
        aliases.update(dict.fromkeys(names, ' → '.join(names)))
    return aliases


def bank_liquidity(book, panic):
    assets, need = book.get('liquid_assets'), book.get('4w_outflow')
    legacy = assets is None or need is None
    if legacy:
        # Legacy books omit government loans, refi room and non-household deposits.
        assets = book.get('cash', 0) + max(0, book.get('bonds', 0)) / 2
        need = 4 * book.get('dep', 0) * (0.025 * (3 if panic else 1) + book.get('rate', 0) / 52)
    # EFJ already counts discounted bonds, government loans and each bank's
    # share of undrawn CB capacity. Fund investments are a separate book.
    cash = book.get('cash')
    collateral = max(0, book.get('inv', 0)) / 2
    mask = int(book.get('bind_r', 0))
    reasons = [name for bit, name in enumerate(('LOW_LD', 'ZERO_YIELD', 'YIELD_CAP', 'RESTRUCTURED', 'PANIC'))
               if mask & (1 << bit)]
    rates = {k: book.get(k) for k in ('dep_cap', 'bind_r', 'l4w_u', 'bc_new_m', 'lrate', 'calm', 'dep', 'cash')}
    if 'rate' in book and 'lrate' in book:
        rates.update(drate=book['rate'], spread_pp=round(100*(book['lrate']-book['rate']), 4))
    return dict(**rates, binding_reason=reasons if 'bind_r' in book else None, cash_4w_cov=cash / need if cash is not None and need > 0 else None,
                liquid_4w_cov=(assets + collateral) / need if need > 0 else None,
                inv_collateral_proxy=collateral, liquid_assets=assets, **{'4w_outflow': need},
                coverage_4w=assets / need if need > 0 else None, proxy=legacy)


def gold_points(rows):
    active = [v for enabled, v, _ in rows if enabled and v is not None]
    return dict(convertible_months=len(active), proxy=any(p for _, _, p in rows),
                **{f'within_{label}_pct': 100 * sum(abs(v - 1) <= band + 1e-10 for v in active)
                   / len(active) if active else None
                   for label, band in [('1_5', .015), ('3', .03)]})


def record_deposit_minimum(checks, source, fields, date, country, key='dep'):
    """Observe raw balances before summing or replacing a monthly snapshot."""
    if key not in fields:
        return
    minima = checks.setdefault('deposit_minima', {})
    value = fields[key]
    if source not in minima or value < minima[source]['value']:
        minima[source] = dict(value=value, date=date, country=country)


def month_index(m):
    return 12 * m[0] + m[1]


def small_failure(d, gdp, books):
    # Missing event bases must never suppress a failure.
    dep, home = d.get('dep'), d.get('home_dep')
    return bool(books and books > 1 and gdp and gdp > 0 and home and home > 0
                and dep is not None and 0 <= dep < min(100, .001 * home)
                and all(k in d and 0 <= d[k] < .0001 * gdp
                        for k in ('cb_loss', 'pop_loss', 'fund_loss', 'rescue', 'hole')))


def crisis_episodes(rows, sovereign):
    # Retain declarations independently. Only the principal event carries the loss.
    def calendar_day(row):
        return _date(*row[2], int(DATE_RE.match(row[1]).group(2)))

    groups, out = {}, []
    for row in sorted(rows, key=lambda r: r[0]):
        day, _, mo, country, kind, *_ = row
        if kind == 'bankruptcy_declared':
            groups.pop((country, 'panic'), None)
        gap = {'default': 3, 'parity': 1, 'panic': 3}.get(kind)
        if gap is None:
            out.append(row)
            continue
        key = country, kind
        prev = groups.get(key)
        if prev and ((calendar_day(row) - calendar_day(prev[-1])).days <= 90 if kind == 'panic' else
                     month_index(mo) - month_index(prev[-1][2]) <= gap):
            prev.append(row)
        else:
            groups[key] = [row]
            out.append(groups[key])
    for group in out:
        if isinstance(group, tuple):
            yield group
            continue
        first, last = group[0], group[-1]
        detail = first[6]
        if first[4] == 'default':
            losses = sum(e.get('woff', 0) for e in sovereign if e['country'] == first[3]
                         and e['event'] == 'principal_writeoff' and day_num(e['date']) >= first[0]
                         and month_index(ym(e['date'])) <= month_index(last[2]) + 3)
            detail = f'Входов в дефолт {len(group)}, списано {fmt(losses)}'
        elif first[4] == 'parity':
            detail = f'Шагов {len(group)} · {detail}'
            if first != last:
                detail += ' … ' + last[6]
        elif len(group) > 1:
            detail += f' · паник {len(group)}'
        if len(group) > 1:
            detail += ' · до ' + last[1]
        yield (*first[:6], detail, first[7])


POLICIES = {'debt': 'Срок госдолга', 'tax': 'Налог на капитал',
            'bc': 'Льготный кредит', 'bridge': 'Мост ЦБ'}
POLICY_EVENTS = ('on', 'off', 'use', 'repay', 'resolution', 'loss')


def record_policy(chk, who, parts):
    if len(parts) < 7 or parts[4] not in POLICIES or parts[5] not in POLICY_EVENTS:
        return
    key, event = parts[4:6]
    data = chk.setdefault('policy', {}).setdefault(key, {}).setdefault(who, {})
    data[event] = data.get(event, 0) + 1
    amount = parse_kv(parts[6:])[0].get('amount', 0)
    if amount:
        field = event + '_amount'
        data[field] = data.get(field, 0) + amount


def policy_table(chk):
    rows = []
    for key, name in POLICIES.items():
        countries = chk.get('policy', {}).get(key, {})
        for who, counts in sorted(countries.items()) or [('—', {})]:
            cells = ''.join(f'<td>{counts.get(event, 0)}</td>' for event in POLICY_EVENTS)
            rows.append(f'<tr><td>{name}</td><td>{esc(who)}</td>{cells}</tr>')
    return ('<h3>Государственная политика (EFK)</h3>'
            '<p>Число операций по странам. Удержания налога и выдачи моста считаются отдельно для каждого получателя.</p>'
            '<div class="tw"><table><thead><tr><th>Режим</th><th>Страна</th>'
            '<th>Вкл.</th><th>Выкл.</th><th>Применения</th><th>Платежи по мосту</th>'
            '<th>Санации</th><th>Списания</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table></div>')


def read_run(run_arg, until=9999.0, profile_arg=None, saves_arg=None):
    run_dir, log_path = resolve_log_path(run_arg)
    lim = (int(until), round((until - int(until)) * 100) or 12)

    last = defaultdict(dict)
    metal_day = {}
    avg = defaultdict(lambda: defaultdict(list))
    summ = defaultdict(lambda: defaultdict(float))
    cty = defaultdict(lambda: defaultdict(dict))
    cavg = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))

    # bank books: EFJ|bank_book
    bk_mo = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(float))))
    bk_cnt = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    book_coverage = {}
    bk_last_mo = {}
    bk_last_books = {}

    # branches: EFK|branch_month (preferred) and EFK|branch (fallback)
    br_mo_m = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    br_mo_f = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    br_rows_m = defaultdict(list)
    br_rows_f = defaultdict(list)
    br_last_mo_m = None
    br_last_mo_f = None

    # funds: EFU|dep and EFU|spread
    fd_mo = defaultdict(lambda: defaultdict(dict))
    fd_spread_mo = defaultdict(lambda: defaultdict(dict))
    fd_last = {}
    fd_by_date = defaultdict(dict)
    allc_by_date = defaultdict(dict)

    # companies: EFJ|comp and EFJ|comp_sum
    co_sum_mo = defaultdict(lambda: defaultdict(dict))
    co_last_by_cty = defaultdict(dict)
    co_distress_mo = defaultdict(lambda: defaultdict(int))

    # exchanges: EFD|xch_month
    xch = defaultdict(lambda: defaultdict(dict))
    xlast = {}
    xtot = defaultdict(float)
    has_e_to_g = False
    has_inc_share = False

    # EFF gross monthly flows
    eff_tag = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))))
    eff_world = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0.0, 0.0])))
    has_eff_new = False

    # Feedback & holder losses: [u, m, l, bank_loss, p]
    hl_mo = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0.0]))
    hl_world = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0.0])

    # Monetary unions & clearing
    mu_state = {}
    mu_events = []
    efx_mo = defaultdict(lambda: defaultdict(dict))
    efn_mo = defaultdict(dict)

    # Crisis timeline events
    crises = []
    sovereign_events, gaps = [], []
    prev_panic = {}
    prev_crisis = {}

    # Diagnostics & checks
    allc = defaultdict(dict)
    joined = country_aliases(log_path, lim)
    gdp0, first_seen, last_seen = {}, {}, {}
    tags = {}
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
        efi_n=0, efi_bad_n=0, efi_bad_max={},
        fails=[], last='',
    )
    other = other_tr = 0.0
    opening, liquidity, failures, subscriptions = {}, [], [], []
    fx_points = defaultdict(dict)
    fx_breaches, bank_counts, deposit_snapshot = {}, {}, {}
    debt_stress = []
    mo0 = None
    items = {}
    raw_speed_pts = []
    wall_day_offset = 0
    prev_wall_sec = None

    with open(log_path, encoding='utf-8', errors='replace') as fh:
        for line_no, raw_ln in enumerate(fh, 1):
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
                        raw_speed_pts.append((_date(int(m_dt.group(3)), MON[m_dt.group(1)], int(m_dt.group(2))).toordinal(), ws + wall_day_offset))
                    except ValueError:
                        pass

            pre, dt_str, who, k3 = p[0], p[1], joined.get(p[2], p[2]), p[3]
            summ['o.lines'][mo] += 1

            # --- EFF gross monthly flows ---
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

            # --- World object counters & EFI bad_* checks ---
            if pre == 'EFI' and who == 'WORLD':
                d, _ = parse_kv(p[3:])
                chk['efi_n'] += 1
                last['o.claims'][mo] = d.get('n_m', 0) + d.get('n_b', 0) + d.get('n_f', 0) + d.get('n_s', 0) + d.get('n_e', 0)
                row_bad = False
                for bk in ('bad_m', 'bad_b', 'bad_f', 'bad_s', 'bad_e', 'bad_co', 'orph'):
                    if bk in d:
                        bv = abs(d[bk])
                        if bv > chk['efi_bad_max'].get(bk, 0.0):
                            chk['efi_bad_max'][bk] = round(bv, 4)
                        if bv > 0.01:
                            row_bad = True
                if row_bad:
                    chk['efi_bad_n'] += 1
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
                bank_counts[who] = d.get('n')
                book_coverage[who, mo] = d.get('n')
                bsub[dt_str] += d.get('n', 0)
            elif pre == 'EFU':
                summ['o.funds_l'][mo] += 1
                if k3 == 'spread':
                    d, _ = parse_kv(p[4:])
                    for k in ('buy', 'sell', 'qty', 'debt', 'nav', 'loss', 'units_lost', 'writeoff'):
                        if k in d:
                            fd_spread_mo[who][k][mo] = d[k]
                            if k != 'nav':
                                summ['fds.' + k][mo] += d[k]
                else:
                    d, _ = parse_kv(p[3:])
                    record_deposit_minimum(chk, 'EFU', d, dt_str, who, 'dep')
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
                record_deposit_minimum(chk, 'EFW.comp_dep', d, dt_str, who, 'comp_dep')
                record_deposit_minimum(chk, 'EFW.all', d, dt_str, who, 'deposits')
                if 'hoard_tr' in d and 'trm' not in d:
                    d['trm'] = d['hoard_tr']
                if 'inc_share' in d:
                    has_inc_share = True
                if d.get('gload', 0) > .65 or d.get('term_fund', 0) > 0:
                    debt_stress.append(dict(country=who, date=dt_str, **{
                        k: d.get(k) for k in ('gload', 'term_fund', 'rlimit', 'credit', 'debt', 'inc', 'exp', 'grate')}))
                for key, amount in account_facts(d).items():
                    d[key] = amount
                    summ['a.' + key][mo] += amount
                allc_rec = dict(d, _date=dt_str, _tag=st.get("tag"))
                allc[who] = allc_rec
                allc_by_date[dt_str][who] = allc_rec
                tg = st.get('tag')
                if tg:
                    tags[who] = tg if tag_to_name.get(tg, who) == who else tg + '#rebel'
                    if tg not in tag_to_name:
                        tag_to_name[tg] = who
                if 'leak_cum' in d:
                    mk = st.get('mkt', '?')
                    rec = (mk, d['leak_cum'], d.get('gap_cum'))
                    if who not in lk_first and mo != mo0:
                        lk_first[who] = rec
                    if who in lk_first:
                        lk_last[who] = rec
                first_seen.setdefault(who, mo)
                last_seen[who] = mo
                gdp0.setdefault(who, d.get('gdp', 0.0))
                for k in ALL_KEYS:
                    if k in d:
                        cty[who][k][mo] = d[k]
                for k in ('pool', 'm2', 'gdp', 'debt', 'credit', 'popm', 'savings', 'treasury', 'bkcap', 'loans',
                          'deposits', 'popm_cb', 'popm_bank', 'bonds_abroad', 'cbm', 'trm', 'bankm',
                          'comp_dep', 'liab_conv', 'res_conv', 'inc', 'exp', 'govlv', 'privlv'):
                    if k in d:
                        summ['a.' + k][mo] += d[k]
                if 'popm_target' in d and 'savings' in d:
                    summ['a.target_money'][mo] += d['popm_target'] * (d['savings'] + d.get('popm', 0))
                pv = int(d.get('panic', 0))
                if pv > 0 and prev_panic.get(who, 0) == 0:
                    crises.append((day_num(dt_str), dt_str, mo, who, 'panic', 'warn',
                                   f'Доверие {d.get("trust", 0):.2f}, радикалы {100 * d.get("radical", 0):.1f}%', None))
                prev_panic[who] = pv
            elif pre == 'EFW' and len(p) > 4 and k3 == 'acc':
                d, _ = parse_kv(p[4:])
                record_deposit_minimum(chk, 'EFW.acc', d, dt_str, who, 'deposits')
                if 'deposits' in d:
                    deposit_snapshot[who] = (d['deposits'], dt_str)
                if mo == mo0 and 'm0' in d and 'm2' in d:
                    # Preserve the first observation even when notes have not been seeded.
                    opening.setdefault(who, dict(date=dt_str, month='%04d.%02d' % mo,
                                                 m0=d['m0'], m2=d['m2'],
                                                 m2_m0=d['m2'] / d['m0'] if d['m0'] > 0 else None))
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
                legacy = 'convertible' not in d or 'vtp' not in d
                active = (d.get('cb') and d.get('std') in (1, 2, 3, 4)
                          and d.get('cover', 0) > 0 and not d.get('crisis'))
                fx_points[who][mo] = (d.get('convertible', active), d.get('vtp', d.get('strength')), legacy)
                enabled, vtp, _ = fx_points[who][mo]
                if enabled and vtp is not None and abs(vtp - 1) > .0300000001:
                    fx_breaches[who, mo] = dict(country=who, date=dt_str, line=line_no,
                                                vtp=vtp, cover=d.get('cover'), std=d.get('std'))
                else:
                    fx_breaches.pop((who, mo), None)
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
                elif k3 in ('std_switch', 'ai_parity', 'default_dip') or k3.startswith(('je_', 'ld_je_')) or 'fork40' in k3:
                    d, _ = parse_kv(p[4:])
                    if k3 == 'std_switch':
                        crises.append((day_num(dt_str), dt_str, mo, who, 'std_switch', 'warn',
                                       f'Смена стандарта: {STD_LABELS.get(int(d.get("old", 0)), "?")} → {STD_LABELS.get(int(d.get("new", d.get("std", 0))), "?")}', None))
                    elif k3 == 'ai_parity':
                        crises.append((day_num(dt_str), dt_str, mo, who, 'parity', 'warn',
                                       f'Шаг паритета: {d.get("parity_before", 0):.8f} → {d.get("parity", 0):.8f} (cover {d.get("cover", 0):.2f})', None))
                    elif k3 == 'default_dip':
                        crises.append((day_num(dt_str), dt_str, mo, who, 'default_dip', 'bad',
                                       f'Дипломатический дефолт (облигации у держателей: {fmt(d.get("held", 0))})', None))
                    else:
                        crises.append((day_num(dt_str), dt_str, mo, who, 'je', 'warn',
                                       f'Дневник ({k3}): {" ".join(p[4:])[:120]}', None))
                else:
                    d, st = parse_kv(p[3:])
                    mk = st.get('mkt', '?')
                    mkt_of[(who, dt_str)] = mk
                    if 'bal' in d:
                        summ['r.mkt_gap'][mo] += d['bal']
                        if all(k in d for k in ('gap', 'gap_fin', 'gap_psc', 'gap_metal')):
                            gaps.append(dict(country=who, date=dt_str, gap_vanilla=d['bal'] - d['gap_fin']
                                             - d['gap_psc'] - d['gap_metal'], cpi_gap_used=d.get('cpi_gap', d['gap'])))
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
            elif pre == 'EFK' and k3 == 'policy':
                summ['o.policy'][mo] += 1
                record_policy(chk, who, p)
            elif pre == 'EFK' and k3 == 'bank_fail':
                chk['fails'].append(p[1:])
                d, _ = parse_kv(p[4:])
                record_deposit_minimum(chk, 'EFK.home_dep', d, dt_str, who, 'home_dep')
                record_deposit_minimum(chk, 'EFK.bank_fail', d, dt_str, who, 'dep')
                dep = d.get('dep')
                home, basis = d.get('home_dep'), 'event'
                if home is None:
                    home, basis = deposit_snapshot.get(who, (None, None))
                # Older logs compare the prior bank allocation to a newer
                # household ledger. A sole book is the entire allocated base.
                if dep is not None and home is not None and dep > home + .00001:
                    if bank_counts.get(who) == 1:
                        home, basis = dep, 'single_bank_book'
                    else:
                        home, basis = None, 'inconsistent'
                world, world_date = deposit_snapshot.get('WORLD', (None, None))
                world_pct = 100 * dep / world if world and dep is not None else None
                gdp = cty[who]['gdp'].get(mo)
                minor = small_failure(d, gdp, book_coverage.get((who, mo)))
                failures.append(dict(country=who, date=dt_str, minor=minor, book=d.get('id'),
                                     losses={k: d.get(k) for k in ('cb_loss', 'pop_loss', 'fund_loss', 'rescue', 'hole')},
                                     dep=dep, levels=d.get('levels'), home_dep=home,
                                     logged_home_dep=d.get('home_dep'), home_basis=basis,
                                     world_dep=world, world_basis=world_date,
                                     affected_dep_share_pct=100 * min(dep, home) / home
                                     if home and dep is not None else None,
                                     world_affected_dep_pct=world_pct,
                                     world_affected_dep_share_pct=world_pct))
                cbl = d.get('cb_loss', 0.0)
                crises.append((day_num(dt_str), dt_str, mo, who, 'bank_minor' if minor else 'bank_fail', 'bad',
                               f'Банкротство банка: остаток после списания ЦБ {fmt(d.get("hole", 0))}, потери населения {fmt(d.get("pop_loss", 0))}',
                               cbl))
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
            elif pre == 'EFJ' and k3 == 'opening_money' and mo == mo0:
                d, _ = parse_kv(p[4:])
                if d.get('m0', 0) > 0 and 'm2' in d:
                    opening[who] = dict(date=dt_str, month='%04d.%02d' % mo, m0=d['m0'], m2=d['m2'],
                                        m2_m0=d['m2'] / d['m0'])
            elif pre == 'EFJ' and k3 == 'sovereign_event':
                d, st = parse_kv(p[4:])
                event = st.get('event')
                sovereign_events.append(dict(country=who, date=dt_str, event=event, **d))
                if event == 'default_enter':
                    crises.append((day_num(dt_str), dt_str, mo, who, 'default', 'warn', 'Эпизод дефолта', None))
                elif event == 'bankruptcy_declared':
                    crises.append((day_num(dt_str), dt_str, mo, who, event, 'bad', 'Объявлено банкротство страны', None))
            elif pre == 'EFJ' and k3 == 'early_subscription':
                d, st = parse_kv(p[4:])
                subscriptions.append(dict(country=who, date=dt_str, pop_units=d.get('pop_units'),
                                          pre_mutual=d.get('pre_mutual'), subscriber_class=st.get('class')))
            elif pre == 'EFJ' and k3 == 'bank_book':
                d, st = parse_kv(p[4:])
                record_deposit_minimum(chk, 'EFJ.bank_book', d, dt_str, who, 'dep')
                kind = st.get('kind', 'other')
                liquidity.append(dict(country=who, date=dt_str, kind=kind,
                                      **bank_liquidity(d, cty[who]['panic'].get(mo, 0))))
                agg = bk_mo[who][mo][kind]
                bk_cnt[who][mo][kind] += 1
                lv = max(1.0, d.get('levels', 1.0))
                for k in ('levels', 'cap', 'dep', 'cc', 'bc', 'cbd', 'inv', 'mg', 'ms', 'cash', 'inc', 'free',
                          'bonds', 'shares', 'units', 'inc_month', 'exp', 'woff'):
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
                bk_last_books[who].append(dict(d, kind=kind, status=book_status(d)))
            elif pre == 'EFJ' and k3 == 'comp':
                cname = p[4] if len(p) > 4 else '?'
                d, _ = parse_kv(p[5:])
                co_last_by_cty[who][cname] = dict(d, name=cname, _date=dt_str)
                if d.get('distress', 0) > 0:
                    co_distress_mo[who][mo] += 1
            elif pre == 'EFJ' and k3 == 'comp_sum':
                d, _ = parse_kv(p[4:])
                record_deposit_minimum(chk, 'EFJ.comp_sum', d, dt_str, who, 'comp_dep')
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
                # Victoria uses a 365-day year, including 1840.
                day = int(DATE_RE.match(dt_str).group(2))
                try:
                    close_day = mo[0]*365 + _date(2001, mo[1], day).timetuple().tm_yday
                except ValueError:
                    close_day = None
                for k, v in d.items():
                    avg['m.' + k][mo].append(v)
                    if k in ('buy_g', 'sell_g', 'buy_s', 'sell_s'):
                        last['m.last_' + k][mo] = v
                        metal_day[k, mo] = close_day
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
                record_deposit_minimum(chk, 'EFJ.other', d, dt_str, who, 'dep')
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
                d, st = parse_kv(p[4:])
                # Decode composite e_to_g=v1/v2/v3/v4 (commit 27d4759e+) safely
                raw_e = st.get('e_to_g')
                if raw_e and '/' in raw_e:
                    ep = raw_e.split('/')
                    if len(ep) == 4:
                        ok_e = True
                        for ei, ev in enumerate(ep, 1):
                            try:
                                d[f'to_e{ei}_g'] = float(ev)
                            except ValueError:
                                ok_e = False
                        if ok_e:
                            has_e_to_g = True
                if 'to_fx_g' not in d and 'to_m_g' in d:
                    d['to_fx_g'] = d['to_m_g']
                d.pop('to_m_g', None)
                # v41: fall back to high-precision to_b_f when integer-rounded to_b_g is 0 (legacy v40 logs).
                if d.get('to_b_g', 0) == 0 and d.get('to_b_f', 0) > 0:
                    d['to_b_g'] = d['to_b_f']
                split_cap(d)
                xch_keys = (*CAP_KEYS,
                    'to_g', 'to_fx_g', 'to_b_g', 'to_s_g', 'to_e_g', 'to_f_g',
                    'f_prim_g', 'f_sec_g',
                    'to_e1_g', 'to_e2_g', 'to_e3_g', 'to_e4_g',
                    'heat', 'cap_g', 'cap_base_g', 'members', 'nav', 'foreign',
                    'deals', 'assets', 'fee_g', 'fund_arb', 'bid_vol', 'ask_vol', 'freeze',
                )
                for k in xch_keys:
                    if k in d:
                        xch[who][k][mo] = d[k]
                for wk in (*CAP_KEYS, 'cap_g', 'to_g', 'to_fx_g', 'to_b_g', 'to_s_g', 'to_e_g', 'to_f_g',
                           'f_prim_g', 'f_sec_g', 'fund_arb',
                           'to_e1_g', 'to_e2_g', 'to_e3_g', 'to_e4_g'):
                    if wk in d:
                        summ['x.' + wk][mo] += d[wk]
                xtot[who] += d.get('to_g', 0)
                xlast[who] = dict(d, _date=dt_str)
                if d.get('freeze', 0) > 0:
                    crises.append((day_num(dt_str), dt_str, mo, who, 'xch_freeze', 'warn',
                                   f'Заморозка биржи (freeze={int(d["freeze"])})', None))

    br_mo = br_mo_m if br_mo_m else br_mo_f
    br_rows_by_mo = br_rows_m if br_rows_m else br_rows_f
    br_last_mo = br_last_mo_m if br_rows_m else br_last_mo_f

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
    # A rotated log can lose the start of the country dump including EFI.
    # Exclude incomplete snapshots before building *any* aligned series. Keep
    # dated events and the calendar gap. GDP alone is not evidence of loss.
    counts = summ.get('o.countries', {})
    claims = last.get('o.claims', {})
    sizes = sorted(x for x in counts.values() if x)
    median_size = sizes[len(sizes) // 2] if sizes else 0
    lost = set()
    for j, m in enumerate(months):
        n = counts.get(m, 0)
        neighbors = [months[i] for i in (j - 1, j + 1) if 0 <= i < len(months)]
        missing_dump = (neighbors and m not in claims and
                        all(k in claims and n < counts.get(k, 0) for k in neighbors))
        if (n and n < 0.8 * median_size) or missing_dump:
            lost.add(m)
    chk['lost'] = ['%04d.%02d' % m for m in sorted(lost)]
    months = [m for m in months if m not in lost]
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
                key = f'{side}_{metal}'
                prev, cur = ms[j-1:j+1]
                end = metal_day[key, cur]
                begin = metal_day[key, prev]
                if begin is None or end is None:
                    continue
                weeks, rem = divmod(end - begin, 7)
                start = cur[0]*365 + _date(2001, cur[1], 1).timetuple().tm_yday
                delta = dm[cur] - dm[prev]
                if weeks > 0 and not rem and delta >= 0 and begin + 7 >= start:
                    wk[cur] = delta / weeks / u
            S[f'm.{side}w_{metal}'] = ser(wk)
        S[f'k.fill_{metal}'] = ser({
            m: sum(f * b for f, b in fills[m][metal]) / sum(b for _, b in fills[m][metal])
            for m in fills if fills[m][metal]
        })
        S[f'k.short_{metal}'] = ser({
            m: sum(1 for f, _ in fills[m][metal] if f < 0.99)
            for m in fills if fills[m][metal]
        })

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
    fd_last = {c: d for c, d in fd_last.items() if c in allc_final}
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

    PLOT_CTY_KEYS = (
        'gdp', 'treasury', 'debt', 'credit', 'bonds_abroad', 'deposits', 'loans', 'bkcap', 'pool',
        'cbdebt', 'cbm', 'trm', 'savings', 'popm', 'comp_dep', 'bcash', 'm0', 'm1', 'm2', 'm3', 'cash_want',
        'liab_conv', 'res_conv', 'popm_share', 'popm_target', 'base_rate', 'ib_rate', 'grate', 'infl',
        'price', 'cover', 'trust', 'radical', 'loyalist', 'panic', 'inc', 'exp', 'govlv', 'privlv',
        'sol', 'literacy', 'inc_share',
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
                arr = ser_c(dm, 4 if k in ('base_rate', 'ib_rate', 'grate', 'infl', 'inc_share') else None)
                if arr is not None:
                    cc[k] = arr
        if 'm0' not in cc and 'savings' in cty[c] and 'deposits' in cty[c]:
            m0_est = {m: max(0.0, cty[c]['savings'][m] - cty[c]['deposits'].get(m, 0.0)) for m in cty[c]['savings']}
            arr = ser_c(m0_est)
            if arr is not None:
                cc['m0_est'] = arr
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
        for k in ('strength', 'gpm', 'std', 'crisis', 'clr_metal', 'clr_hume', 'clr_paid', 'clr_got', 'clr_debt'):
            dm = efx_mo.get(c, {}).get(k)
            if dm:
                arr = ser_c(dm)
                if arr is not None:
                    cc['fx_' + k] = arr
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
        if c in cavg and 'bk_over' in cavg[c]:
            arr_ov = ser_c({m: sum(v) / len(v) for m, v in cavg[c]['bk_over'].items() if v})
            if arr_ov is not None:
                cc['bk_over'] = arr_ov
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
        if c in hl_mo:
            for ci, cname in ((0, 'u'), (1, 'm'), (2, 'l'), (4, 'p')):
                arr = ser_c({m: v[ci] for m, v in hl_mo[c].items()})
                if arr is not None:
                    cc['hl_' + cname] = arr
        C[c] = cc

    # World GDP/bank-weighted aggregates
    w_infl, w_grate, w_real, w_lrate, w_drate = {}, {}, {}, {}, {}
    w_trust, w_trust_min, w_rad, w_panic_cnt, w_co_dist, w_crunch_cnt = {}, {}, {}, {}, {}, {}
    w_inc_sh, w_sol, w_lit = {}, {}, {}
    # Aggregate bank books by country and month before rounding for display.
    bank_end = defaultdict(dict)
    for c, monthly in bk_mo.items():
        for m, books in sorted(monthly.items()):
            for key in BANK_KEYS:
                values = [b[key] for b in books.values() if key in b]
                if values:
                    bank_end[c][key] = sum(values)
                    summ['bank.' + key][m] += sum(values)
    for key, monthly in summ.items():
        if key.startswith('bank.'):
            S[key] = ser(monthly)
    cycle = defaultdict(lambda: defaultdict(int))

    def record(c, m, key, value=1):
        for scope in (c, 'WORLD'):
            cycle[scope][key] += value
        summ['events.' + key][m] += value

    in_crunch = set()
    stress_since = {}
    confirmed = set()
    credit = {}
    for c, monthly in bk_mo.items():
        for m, books in monthly.items():
            n = sum(bk_cnt[c][m].values())
            if n and n == book_coverage.get((c, m)) and all('bc' in b and 'cc' in b for b in books.values()):
                credit[c, month_index(m)] = sum(b['bc'] + b['cc'] for b in books.values())
    gold = defaultdict(float)
    covered = defaultdict(float)
    rates = {}
    big_set = set(big[:12])
    for m in months:
        g_inf_num = g_inf_den = g_gr_num = g_gr_den = 0.0
        g_inc_num = g_inc_den = g_sol_num = g_sol_den = g_lit_num = g_lit_den = 0.0
        bk_lr_num = bk_dr_num = bk_lv_den = 0.0
        tr_num = tr_den = rad_num = rad_den = 0.0
        t_min = None
        p_cnt = c_dist = cr_cnt = 0
        for c in all_countries:
            cd = cty[c]
            gw = max(0.0, cd.get('gdp', {}).get(m, 0.0))
            rate = efx_mo.get(c, {}).get('gpm', {}).get(m)
            if rate and rate > 0:
                rates[c] = rate
            if gw > 0:
                gpm = rates.get(c)
                if gpm:
                    covered[m] += gw
                    gold[m] += gw * gpm
                    bank_end[c]['gdp_gold'] = gw * gpm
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
                incv = cd.get('inc_share', {}).get(m)
                if incv is not None and math.isfinite(incv):
                    g_inc_num += incv * gw
                    g_inc_den += gw
                solv = cd.get('sol', {}).get(m)
                if solv is not None and math.isfinite(solv):
                    g_sol_num += solv * gw
                    g_sol_den += gw
                litv = cd.get('literacy', {}).get(m)
                if litv is not None and math.isfinite(litv):
                    g_lit_num += litv * gw
                    g_lit_den += gw
            if cd.get('panic', {}).get(m, 0) > 0:
                p_cnt += 1
            cdi = co_distress_mo.get(c, {}).get(m, 0)
            c_dist += cdi
            ov_list = cavg.get(c, {}).get('bk_over', {}).get(m)
            has_ov = bool(ov_list and (sum(ov_list) / len(ov_list)) > 0)
            panic = cd.get('panic', {}).get(m, 0) > 0
            month_no = month_index(m)
            stress = cdi > 0 or has_ov
            drop = (all((c, i) in credit for i in range(month_no - 3, month_no + 1))
                    and credit[c, month_no - 3] > 0 and credit[c, month_no] <= .95 * credit[c, month_no - 3])
            if not panic and (drop or (stress and stress_since.get(c) == month_no - 1)):
                if c not in confirmed:
                    record(c, m, 'crunch_confirmed')
                    confirmed.add(c)
            else:
                confirmed.discard(c)
            if stress and not panic:
                stress_since[c] = month_no
            if stress or panic:
                cr_cnt += 1
                if c not in in_crunch:
                    record(c, m, 'crunch')
                    record(c, m, 'crunch_panic' if panic else 'crunch_solo')
                    in_crunch.add(c)
            elif m in cd.get('gdp', {}):
                in_crunch.discard(c)
            if c in bk_mo and m in bk_mo[c]:
                # v35: gold-weight (x gpm) world bank rates/spreads so devalued currencies do not skew aggregates.
                gpm_w = rates.get(c) or 1.0
                for vals in bk_mo[c][m].values():
                    lvw = vals.get('_lv_w', 0.0)
                    if lvw > 0:
                        bk_dr_num += vals.get('_rate_w', 0.0) * gpm_w
                        bk_lr_num += vals.get('_lrate_w', 0.0) * gpm_w
                        bk_lv_den += lvw * gpm_w
        if g_inf_den > 0:
            w_infl[m] = g_inf_num / g_inf_den
        if g_gr_den > 0:
            w_grate[m] = g_gr_num / g_gr_den
        if g_inc_den > 0:
            w_inc_sh[m] = g_inc_num / g_inc_den
        if g_sol_den > 0:
            w_sol[m] = g_sol_num / g_sol_den
        if g_lit_den > 0:
            w_lit[m] = g_lit_num / g_lit_den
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
    if w_inc_sh:
        S['a.inc_share_w'] = ser(w_inc_sh, 4)
    if w_sol:
        S['a.sol_w'] = ser(w_sol, 3)
    if w_lit:
        S['a.lit_w'] = ser(w_lit, 4)

    # World velocity V = GDP / M2
    v_vel = {}
    for j, m in enumerate(months):
        gv = (S.get('a.gdp') or [None])[j] if j < len(S.get('a.gdp') or []) else None
        mv = (S.get('w.m2') or S.get('a.m2') or [None])[j] if j < len(S.get('w.m2') or S.get('a.m2') or []) else None
        if gv and mv and mv > 0:
            v_vel[m] = gv / mv
    if v_vel:
        S['a.vel_w'] = ser(v_vel, 3)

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

    # Exchanges (keep up to 24 in X so peripheral exchanges are visible)
    latest_exchange = max((ym(d['_date']) for d in xlast.values()), default=None)
    for c, d in xlast.items():
        d['_closed'] = (ym(d['_date']) != latest_exchange or d.get('freeze', 0) < 0
                        or (c in allc and c not in allc_final))
    xs = sorted(xlast, key=lambda c: (xlast[c]['_closed'], xlast[c].get('freeze', 0) > 0, -xtot[c]))
    X = {c: {k: ser(dm) for k, dm in xch[c].items()} for c in xs[:24]}
    for c in xs:
        xlast[c]['_total'] = xtot[c]

    # Speed
    S['spd'] = []
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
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
        by_q = defaultdict(list)
        for g_ord, sec in sorted(raw_speed_pts):
            d_obj = _date.fromordinal(g_ord)
            by_q[(d_obj.year, (d_obj.month - 1) // 3)].append((g_ord, sec))
        for (y, q), qp in sorted(by_q.items()):
            if len(qp) >= 2 and qp[-1][0] > qp[0][0]:
                sl = (qp[-1][1] - qp[0][1]) / ((qp[-1][0] - qp[0][0]) / 30.4375)
                if 0 < sl < 3600:
                    S['spd'].append([round(y + q / 4 + 0.125, 3), round(sl, 2)])

    br_last_rows = br_rows_by_mo.get(br_last_mo, [])[:80] if br_last_mo else []

    co_top = {}
    for c, cmap in co_last_by_cty.items():
        co_top[c] = sorted(cmap.values(), key=lambda r: -(r.get('levels', 0) * 1000 + r.get('acc', 0)))[:15]

    S['a.gdp_gold'] = ser(gold)
    S['a.fx_coverage_pct'] = ser({m: 100 * v / summ['a.gdp'][m] for m, v in covered.items()
                                 if summ['a.gdp'].get(m)})
    for _, _, m, c, kind, _, _, _ in crises:
        if kind in ('default', 'parity', 'panic'):
            record(c, m, kind + '_raw')
    crises = list(crisis_episodes(crises, sovereign_events))
    for _, _, m, c, kind, _, _, loss in crises:
        record(c, m, kind)
        if kind == 'panic':
            record(c, m, 'bank_run')
        if loss is not None:
            record(c, m, 'cb_loss', loss)
    for key in CYCLE_KEYS:
        S['events.' + key] = [summ['events.' + key].get(m, 0) for m in months]
    for c, cd in cty.items():
        for key in ('bankm', 'bkcap', 'bonds_abroad', 'debt', 'gdp'):
            dm = cd.get(key)
            if dm:
                bank_end[c][key] = dm[max(dm)]
    crises = [r for r in crises if r[4] != 'bank_minor']
    crises_out = [[dt_s, c, kind, sev, det, cbl] for _, dt_s, _, c, kind, sev, det, cbl in crises]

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

    prof_path = find_profile_csv(run_dir, profile_arg)
    profile = read_profile_csv(prof_path) if prof_path else None

    # Save slice integration (0% in-game CPU overhead)
    saves_src = find_saves_source(run_dir, saves_arg)
    cohort_names = set(big[:12]) | {tag_to_name[tg] for tg in QUICK_TAGS if tg in tag_to_name}
    saves_model = None
    if saves_src:
        raw_slices = load_raw_saves(saves_src)
        logs = {}
        save_dates = {sl['meta'].get('game_date') for sl in raw_slices}
        for dt, countries in allc_by_date.items():
            match = DATE_RE.match(dt)
            if not match or not ym(dt):
                continue
            y, m = ym(dt)
            day = f'{y}.{m}.{int(match[2])}'
            if day not in save_dates:
                continue
            snapshot = {}
            for name, rec in countries.items():
                tag = rec.get('_tag')
                if tag:
                    fund = fd_by_date.get(dt, {}).get(name, {})
                    snapshot[tag] = None if tag in snapshot else {
                        **rec, **{k: fund[k] for k in ('units', 'shares') if k in fund}}
            logs[day] = snapshot
        saves_model = build_saves_model(raw_slices, tag_to_name, cohort_names, logs)

    END_KEYS = (
        'gdp', 'm2', 'treasury', 'debt', 'inc', 'exp', 'pool', 'bkcap', 'deposits', 'loans',
        'savings', 'popm', 'trm', 'base_rate', 'ib_rate', 'grate', 'rate_src', 'std',
        'inc_share', 'trust', 'radical', 'sol', 'literacy', 'cover',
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
    if run_name in ('normalized', 'full_10yr'):
        run_name = os.path.basename(os.path.dirname(run_dir))

    exchanges = {}
    for name, series in xch.items():
        heat = sorted(series.get('heat', {}).values())
        arb = list(series.get('fund_arb', {}).values())
        exchanges[name] = dict(
            heat=dict(months=len(heat), max=heat[-1], p95=heat[math.ceil(.95 * len(heat)) - 1],
                      above_1_05_pct=100 * sum(h > 1.05 for h in heat) / len(heat)) if heat else None,
            spread_fund_turnover=dict(months=len(arb), total=sum(arb), max=max(arb)) if arb else None)
    for c, row in opening.items():
        row['tag'] = tags.get(c, c)
        if row['m2_m0'] is not None:
            row.update(first_valid_month=row['month'], first_valid_m2_m0=row['m2_m0'])
            continue
        data = cty[c] if c != 'WORLD' else {k: last['w.' + k] for k in ('m0', 'm2')}
        for month, base in sorted(data['m0'].items()):
            if base > 0 and month in data['m2']:
                row.update(first_valid_month='%04d.%02d' % month, first_valid_m2_m0=data['m2'][month] / base)
                break
    points = {c: gold_points(list(rows.values())) for c, rows in fx_points.items()}
    points['WORLD'] = gold_points([r for rows in fx_points.values() for r in rows.values()])
    return dict(
        audit_detail=dict(other=leak, sovereign_events=sovereign_events, gaps=gaps, opening=opening, liquidity=liquidity, failures=failures, convertible=points,
                          breaches=list(fx_breaches.values()), exchanges=exchanges,
                          subscriptions=subscriptions, debt_stress=debt_stress),
        run=run_name,
        gdp_outlier=gdp_outliers(S, C),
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
        bk_last={c: books for c, books in bk_last_books.items() if months and bk_last_mo[c] == months[-1]},
        br_last=br_last_rows,
        co_top=co_top,
        eff_w=EFF_W,
        eff_c=EFF_C,
        has_eff=has_eff_new,
        has_inc_share=has_inc_share,
        has_e_to_g=has_e_to_g,
        crises=crises_out, cycle=dict(cycle), bank_end=dict(bank_end),
        mu_rows=latest_mu(mu_rows),
        mu_events=mu_ev_out,
        profile=profile,
        saves=saves_model,
        new=[c for c, m in first_seen.items() if months and m > months[min(2, len(months) - 1)]],
        gone=[c for c, m in last_seen.items() if months and m < months[-1]],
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


def series_stats(t, arr):
    """Compute exact start, end, delta, rel_pct, min/max with dates, count."""
    pts = [(ti, vi) for ti, vi in zip(t or [], arr or []) if vi is not None and math.isfinite(vi)]
    if not pts:
        return None
    s_t, s_v = pts[0]
    e_t, e_v = pts[-1]
    min_t, min_v = min(pts, key=lambda x: x[1])
    max_t, max_v = max(pts, key=lambda x: x[1])
    delta = e_v - s_v
    rel = (delta / abs(s_v) * 100.0) if abs(s_v) > 1e-9 else None
    return {
        'start': r4(s_v), 'start_t': s_t,
        'end': r4(e_v), 'end_t': e_t,
        'delta': r4(delta),
        'rel_pct': round(rel, 2) if rel is not None else None,
        'min': r4(min_v), 'min_t': min_t,
        'max': r4(max_v), 'max_t': max_t,
        'n': len(pts),
    }


def compute_turning_points(D):
    """Find top 5 sharpest macro turning points (MoM jumps or crisis clusters)."""
    S = D['S']
    t = S.get('t') or []
    pts = []
    checks = [
        ('a.gdp', 'ВВП мира', False),
        ('w.m2', 'M2 мира', False),
        ('a.infl_w', 'Инфляция CPI (п.п.)', True),
        ('a.trust_w', 'Доверие к деньгам (п.п.)', True),
        ('a.loans', 'Кредиты мира', False),
        ('a.debt', 'Госдолг мира', False),
    ]
    for key, lbl, is_abs in checks:
        arr = S.get(key) or []
        best = None
        for i in range(1, min(len(t), len(arr))):
            a, b = arr[i - 1], arr[i]
            if a is None or b is None or not math.isfinite(a) or not math.isfinite(b):
                continue
            if is_abs:
                score = abs(b - a)
                if score > 0.005 and (best is None or score > best[0]):
                    best = (score, t[i], lbl, a, b, b - a, True)
            else:
                if abs(a) > 1e-6:
                    rel = (b - a) / abs(a)
                    if abs(rel) > 0.01 and (best is None or abs(rel) > best[0]):
                        best = (abs(rel), t[i], lbl, a, b, rel * 100.0, False)
        if best:
            _, tm, lb, v0, v1, chg, ab = best
            yr = int(tm)
            mo = min(12, max(1, round((tm - yr) * 12) + 1))
            pts.append({
                'date': f'{yr}.{mo:02d}',
                't': tm,
                'metric': lb,
                'before': r4(v0 * 100 if ab else v0),
                'after': r4(v1 * 100 if ab else v1),
                'change': round(chg * 100 if ab else chg, 2),
                'is_abs': ab,
            })
    pts.sort(key=lambda x: -abs(x['change']))
    return pts[:5]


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


CYCLE_KEYS = ('bank_run', 'bank_fail', 'bank_minor', 'default', 'default_raw', 'bankruptcy_declared',
              'parity', 'parity_raw', 'crunch', 'crunch_solo', 'crunch_panic', 'crunch_confirmed', 'cb_loss')
BANK_KEYS = ('bc', 'cc', 'dep', 'cbd', 'cash', 'inv', 'bonds', 'shares', 'units')
CAP_KEYS = ('cap_m_g', 'cap_cb_m_g', 'cap_b_g', 'cap_f_g', 'cap_s_g', 'cap_e_g', 'securities_cap_g')


def split_cap(d):
    # Old logs contain gross cap only. Missing components are unknown.
    sectors = [f'cap_e{i}_g' for i in range(1, 5)]
    if all(k in d for k in sectors):
        d['cap_e_g'] = sum(d[k] for k in sectors)
    papers = ('cap_b_g', 'cap_f_g', 'cap_s_g', 'cap_e_g')
    if all(k in d for k in papers):
        d['securities_cap_g'] = sum(d[k] for k in papers)


EXCHANGE_KEYS = ('to_g', 'to_fx_g', 'to_s_g', 'to_e_g', 'to_b_g', 'to_f_g',
                 'f_prim_g', 'f_sec_g',
                 'to_e1_g', 'to_e2_g', 'to_e3_g', 'to_e4_g')


def ratio(a, b, scale=100):
    return r4(scale * a / b) if a is not None and b else None


def balance_ratios(row):
    bc, cc = row.get('bc'), row.get('cc')
    row['ld_bc_pct'] = ratio(bc, row.get('dep'))
    row['ld_total_pct'] = ratio(bc + cc if None not in (bc, cc) else None, row.get('dep'))
    for name, a, b in (
        ('cash_dep_pct', 'bankm', 'dep'), ('bkcap_dep_pct', 'bkcap', 'dep'),
        ('ld_pct', 'bc', 'dep'), ('debt_gdp_pct', 'debt', 'gdp'),
        ('bonds_abroad_debt_pct', 'bonds_abroad', 'debt'),
    ):
        row[name] = ratio(row.get(a), row.get(b))


def latest_mu(rows):
    latest = max((day_num(row['date']) for row in rows), default=0)
    return [row for row in rows if day_num(row['date']) == latest]


def gdp_outliers(S, C):
    """Indices of isolated spikes in raw monthly observations, before decimation."""
    t = S['t']
    months = [round(x * 12) for x in t]
    series = {c: cc.get('gdp') for c, cc in C.items()}
    series['WORLD'] = S.get('w.gdp') or S.get('a.gdp')
    result = {}
    for country, values in series.items():
        if not values:
            continue
        n = min(len(values), len(t))
        for i, j in ((0, 1), (n-1, n-2)):
            if (n >= 2 and abs(months[i]-months[j]) == 1 and values[i] and values[j]
                    and values[i] > 2.5 * values[j] > 0):
                result.setdefault(country, []).append(i)
        for i in range(1, n - 1):
            if months[i-1] + 1 != months[i] or months[i] + 1 != months[i+1]:
                continue
            left, current, right = values[i-1:i+2]
            if None not in (left, current, right) and current > 2.5 * (left + right) / 2 > 0:
                result.setdefault(country, []).append(i)
    return result


def audit_series(D):
    # Annual inflation is a fraction.
    S = D['S']
    t = S['t']
    out = {}
    for prefix, keys in [('bank.', BANK_KEYS), ('events.', CYCLE_KEYS), ('x.', EXCHANGE_KEYS),
                         ('a.', ('gdp', 'gdp_gold', 'fx_coverage_pct', 'bankm', 'bkcap', 'debt', 'bonds_abroad') + ACCOUNT_KEYS),
                         ('fd.', ('assets', 'equity', 'debt', 'units', 'arb'))]:
        for key in keys:
            if prefix + key in S:
                out[('fd_' if prefix == 'fd.' else '') + key] = S[prefix + key]
    if 'fd_arb' in out:
        out['spread_fund_turnover'] = out.pop('fd_arb')
    if 'x.cap_g' in S:
        out['market_cap'] = S['x.cap_g']
    for key in CAP_KEYS:
        if 'x.' + key in S:
            out[key] = S['x.' + key]
    # Apply the report's missing-month mask to FX as well as local GDP.
    for key in ('gdp_gold', 'fx_coverage_pct'):
        if key in out:
            out[key] = [v if g else None for v, g in zip(out[key], out.get('gdp', []))]
    saves = D.get('saves') or {}
    world = saves.get('world', {})
    funds = world.get('funds', {})
    si = -1
    clean = list(out.get('gdp', []))
    for country, indices in D.get('gdp_outlier', {}).items():
        if country == 'WORLD':
            continue
        values = D['C'][country]['gdp']
        for i in indices:
            near = [values[j] for j in (i-1, i+1) if 0 <= j < len(values) and j not in indices and values[j]]
            if near and i < len(clean) and clean[i]:
                clean[i] += sum(near)/len(near) - values[i]
    base = cpi = prev = None
    derived = defaultdict(list)
    rates = S.get('a.infl_w') or [None] * len(t)
    for i, x in enumerate(t):
        row = {k: v[i] for k, v in out.items() if i < len(v)}
        balance_ratios(row)
        gdp = row.get('gdp')
        inflation = rates[i]
        if gdp and base is None:
            base, cpi = gdp, 100.0
        elif cpi and inflation is not None and inflation > -1:
            cpi *= (1 + inflation) ** (round((x - prev) * 12) / 12)
        prev = x
        while si + 1 < len(saves.get('t', [])) and saves['t'][si + 1] < x + 1/12 - 0.0005:
            si += 1
        pop = world['pops_tot'][si] if si >= 0 else None
        real = gdp * 100 / cpi if gdp and cpi else None
        adjusted = clean[i] if gdp else None
        row.update(gdp_clean=adjusted, debt_gdp_pct_clean=ratio(row.get('debt'), adjusted),
                   real_gdp_clean=r4(adjusted * 100 / cpi) if adjusted and cpi else None)
        row.update(cpi=r4(cpi) if gdp else None, gdp_local=gdp, real_gdp=r4(real),
                   nominal_gdp_index=ratio(gdp, base), real_gdp_index=ratio(real, base),
                   population=pop, real_gdp_per_capita=ratio(real, pop, 1),
                   securities_cap_gdp_pct=ratio(row.get('securities_cap_g'), row.get('gdp_gold')),
                   market_cap_gdp_pct=ratio(row.get('market_cap'), row.get('gdp_gold')),
                   turnover_cap_pct=ratio(row.get('to_g'), row.get('market_cap')),
                   nav_per_unit=ratio(row.get('fd_equity'), row.get('fd_units'), 1),
                   fund_debt_equity_pct=ratio(row.get('fd_debt'), row.get('fd_equity')))
        for key in ('bank_units', 'pop_units'):
            row[key] = funds[key][si] if si >= 0 and funds.get(key) else None
        for key, value in row.items():
            if key not in out:
                derived[key].append(value)
    out.update(derived)
    return out


def audit_years(t, metrics):
    rows = {}
    for key, values in metrics.items():
        flow = key in CYCLE_KEYS + EXCHANGE_KEYS + ('spread_fund_turnover', 'pop_month')
        for year, value in yearly(t, values, 'sum' if flow else 'last').items():
            rows.setdefault(year, {})[key] = round(value, 5) if key in ACCOUNT_KEYS + ('cb_loss',) else r4(value)
    for row in rows.values():
        balance_ratios(row)
        row['securities_cap_gdp_pct'] = ratio(row.get('securities_cap_g'), row.get('gdp_gold'))
        row['market_cap_gdp_pct'] = ratio(row.get('market_cap'), row.get('gdp_gold'))
        row['turnover_cap_pct'] = ratio(row.get('to_g'), row.get('market_cap'))
    return rows


def world_portfolios(D, si):
    """Match tab 3's world estimate at the save date, including its missing-data fallback."""
    s, saves = D['S'], D['saves']
    w = saves['world']
    i = min(range(len(s['t'])), key=lambda j: abs(s['t'][j] - saves['t'][si]))

    def at(series):
        a = series or []
        return next((v for v in reversed(a[:i+1]) if v is not None),
                    next((v for v in a[i+1:] if v is not None), None))

    dep = max(0, at(s.get('a.deposits')) or 0)
    base = at(s.get('w.m0'))
    cash = max(0, base if base is not None else (at(s.get('a.savings')) or 0) - dep)
    cash += max(0, at(s.get('a.popm')) or 0)
    shares = sum(max(0, at(s.get('x.' + key)) or 0) for key in ('cap_s_g', 'cap_e_g'))
    pu, bu, eq = (w['funds'][k][si] or 0 for k in ('pop_units', 'bank_units', 'equity'))
    eq = eq or at(s.get('fd.equity')) or 0
    funds = max(0, eq * (pu / (pu + bu) if pu + bu else .5) if eq > 0 else pu)
    if w['funds'].get('pop_value'):
        funds = w['funds']['pop_value'][si]
    classes = 'UMLP'
    pops = w['pops']
    wealth = [pops[c]['pop'][si] * max(1, pops[c]['w_mean'][si] or 0) for c in classes]
    lit = max(.15, min(1, pops['M']['lit'][si] or .4))
    result = {c: {} for c in classes}
    for key, amount, access in (
        ('cash', cash, (.5, 1, 1, .85)), ('deposits', dep, (.75, 1, .25, .05)),
        ('direct_shares', shares, (1, .35 * lit, 0, 0)), ('fund_units', funds, (1, .5, .05, 0)),
    ):
        weights = [x * y for x, y in zip(wealth, access)]
        total = sum(weights)
        for c, weight in zip(classes, weights):
            result[c][key] = amount * weight / total if total else None
    early = (w['funds'].get('early_share') or [0] * saves['count'])[si]
    if w.get('techs', {}).get('mutual_funds', [None] * saves['count'])[si] == 0:
        early = 1
    for c in classes:
        result[c]['fund_units'] = (result[c]['fund_units'] or 0) * (1 - early) + (funds * early if c == 'U' else 0)
    return result


def write_audit_jsonl(D, path, html_bytes=None, detail_mode='full'):
    """Write compact machine-readable audit_facts.jsonl before HTML quantization."""
    S = D['S']
    t = S.get('t') or []
    chk = D['chk']
    saves = D.get('saves')
    fe = sum(n for f, n in (D.get('err') or []) if fork_error(f))
    tot_err = sum(n for _, n in (D.get('err') or []))

    lines = []

    def emit(p, v):
        lines.append(json.dumps({'p': p, 'v': v}, ensure_ascii=False, separators=(',', ':')))

    emit(['manifest'], {
        'schema': 'ld_audit_facts.v7',
        'pop_month': 'funded POP consumption since previous EFW snapshot, summed over the period',
        'pop_week': 'last weekly payment per country at EFW snapshot',
        'cap_residual': 'country capital minus active, dormant and liquidating books including local books',
        'tech_progress': 'alive countries and share of save world GDP by acquired technology',
        'policy_matrix': 'independent groups, literacy per workforce, all ownership levels, exact-date EFW loans/deposits and EFU units/shares',
        'liquid_4w_cov': 'EFJ liquid_assets plus 50% of inv (proxy), divided by 4w_outflow',
        'class_portfolios': 'world estimates at saves, tab 3 weights, asset values',
        'default': 'episodes, up to 3 months between entries (default_raw counts entries)',
        'market_cap': 'gross cap_g, including currency. cap_cb_m_g is a subset of cap_m_g',
        'securities_cap_g': 'b + f + s + e1..e4 in gold, unavailable for legacy logs',
        'exchange_turnover_g': 'chart exchanges only, total to_g covers all exchanges',
        'units': {'_pct': 'percent', 'rates': 'fraction unless _pct',
                  'bank_run': 'panic starts (proxy)', 'crunch': 'distress, over-limit or panic starts (proxy)',
                  'cash_dep_pct': '100 × bankm / dep', 'bonds_abroad': 'иностранные облигации',
                  'gdp_gold': 'sum(gdp × gpm)', 'cpi': 'annual inflation compounded monthly',
                  'turnover_cap_pct': 'period to_g / closing cap_g × 100',
                  'population': 'latest save through month end'},
        'run': D.get('run'),
        'until': D.get('until'),
        'lines': chk.get('lines', 0),
        'last_date': chk.get('last', ''),
        'months_count': len(t),
        't_start': t[0] if t else None,
        't_end': t[-1] if t else None,
        'countries_count': len(D.get('countries') or []),
        'has_eff': bool(D.get('has_eff')),
        'has_inc_share': bool(D.get('has_inc_share')),
        'has_e_to_g': bool(D.get('has_e_to_g')),
        'saves_count': saves['count'] if saves else 0,
        'save_dates': saves['dates'] if saves else [],
        'html_bytes': html_bytes,
        'detail_mode': detail_mode,
    })

    emit(['policy'], {key: chk.get('policy', {}).get(key, {}) for key in POLICIES})
    emit(['checks'], {
        'deposit_minima': chk.get('deposit_minima', {}),
        'bank_sum_n': chk.get('bank_sum_n', 0),
        'bank_sum_bad': chk.get('bank_sum_bad', 0),
        'max_diff': chk.get('diff', 0.0),
        'max_mdiff': chk.get('mdiff', 0.0),
        'mdiff_at': chk.get('mdiff_at', ''),
        'branch_n': chk.get('branch_n', 0),
        'branch_bad': chk.get('branch_bad', 0),
        'branch_diff': chk.get('branch_diff', 0.0),
        'efq': chk.get('efq', 0),
        'mrest_g': chk.get('mrest_g', 0.0),
        'mrest_s': chk.get('mrest_s', 0.0),
        'efi_n': chk.get('efi_n', 0),
        'efi_bad_n': chk.get('efi_bad_n', 0),
        'efi_bad_max': chk.get('efi_bad_max') or {},
        'lost_months': chk.get('lost') or [],
        'err_fork': fe,
        'err_total': tot_err,
        'w_leak': D['mkt_world'][0] if D.get('mkt_world') else None,
        'w_gap': D['mkt_world'][1] if D.get('mkt_world') else None,
        'save_reconciliation': saves['reconciliation'] if saves else [],
    })

    metrics = audit_series(D)
    annual = audit_years(t, metrics)
    if 'pop_month' in metrics:
        emit(['monthly', 'households_banks'], {
            't': t, **{k: metrics[k] for k in ACCOUNT_KEYS if k in metrics}})
    world_metrics = {}
    for key, values in metrics.items():
        stats = series_stats(t, values)
        if stats:
            if key in CYCLE_KEYS + EXCHANGE_KEYS + ('spread_fund_turnover', 'pop_month'):
                stats['total'] = round(sum(v for v in values if v is not None), 5)
            world_metrics[key] = stats
    for k in (
        'a.gdp', 'w.m0', 'w.m1', 'w.m2', 'w.m3', 'a.vel_w', 'a.pool', 'w.bkcap',
        'w.deposits', 'w.loans', 'a.debt', 'a.bonds_abroad', 'a.treasury', 'a.trm',
        'a.popm', 'a.savings', 'a.infl_w', 'a.lrate_w', 'a.drate_w', 'a.real_w',
        'a.grate_w', 'a.trust_w', 'a.rad_w', 'a.inc_share_w', 'fd.assets', 'fd.equity',
        'fd.debt', 'fd.arb', 'x.to_g', 'x.to_s_g', 'x.to_e_g', 'x.to_b_g', 'x.to_f_g',
        'x.f_prim_g', 'x.f_sec_g', 'x.to_fx_g',
        'x.to_e1_g', 'x.to_e2_g', 'x.to_e3_g', 'x.to_e4_g', 'w.other',
    ):
        st = series_stats(t, S.get(k))
        if st:
            world_metrics[k] = st
    emit(['epoch', 'world'], {
        'metrics': world_metrics,
        'exchanges': {name: {'total_to': r4(data.get('_total')), 'cap_g': r4(data.get('cap_g')), **{k: r4(data.get(k)) for k in CAP_KEYS}}
                      for name, data in D.get('xend', {}).items()},
        'index_base_t': world_metrics.get('cpi', {}).get('start_t'),
        'turning_points': compute_turning_points(D),
    })

    # Yearly aggregates
    y_keys = [
        ('gdp', 'a.gdp', 'last'), ('m0', 'w.m0', 'last'), ('m2', 'w.m2', 'last'),
        ('m3', 'w.m3', 'last'), ('pool', 'a.pool', 'last'), ('bkcap', 'w.bkcap', 'last'),
        ('deposits', 'w.deposits', 'last'), ('loans', 'w.loans', 'last'),
        ('debt', 'a.debt', 'last'), ('bonds_abroad', 'a.bonds_abroad', 'last'),
        ('popm', 'a.popm', 'last'), ('other', 'w.other', 'last'),
        ('infl_w', 'a.infl_w', 'avg'), ('lrate_w', 'a.lrate_w', 'avg'),
        ('drate_w', 'a.drate_w', 'avg'), ('real_w', 'a.real_w', 'avg'),
        ('trust_w', 'a.trust_w', 'last'), ('rad_w', 'a.rad_w', 'last'),
    ]
    ymap = {lbl: yearly(t, S.get(sk), fn) for lbl, sk, fn in y_keys}
    spd_y = {}
    for x, v in S.get('spd') or []:
        spd_y.setdefault(int(x), []).append(v)
    spd_avg = {y: round(sum(vs) / len(vs), 2) for y, vs in spd_y.items()}
    all_yrs = sorted({y for m in ymap.values() for y in m} | set(spd_avg))
    y_rows = []
    exchange_years = {name: yearly(t, data.get('to_g'), 'sum')
                      for name, data in D.get('X', {}).items()}
    for y in all_yrs:
        row = {'year': y}
        for lbl, _, _ in y_keys:
            if y in ymap[lbl]:
                row[lbl] = r4(ymap[lbl][y])
        if y in spd_avg:
            row['spd'] = spd_avg[y]
        row.update(annual.get(y, {}))
        row['exchange_turnover_g'] = {name: r4(values[y]) for name, values in exchange_years.items()
                                      if y in values}
        for key in ('infl_w', 'lrate_w', 'drate_w', 'real_w', 'rad_w'):
            if key in row:
                row[key + '_pct'] = r4(row[key] * 100)
        y_rows.append(row)
    emit(['yearly'], y_rows)

    # Top-15 countries + SWI
    tags_map = D.get('tags') or {}
    swi_c = next((c for c, tg in tags_map.items() if tg == 'SWI'), None)
    top_c = list((D.get('countries') or [])[:15])
    if swi_c and swi_c not in top_c:
        top_c.append(swi_c)
    for c in top_c:
        e = (D.get('end') or {}).get(c) or {}
        cc = (D.get('C') or {}).get(c) or {}
        tg = tags_map.get(c, c[:6])
        balance = dict(D.get('bank_end', {}).get(c, {}))
        balance_ratios(balance)
        emit(['top_countries', tg], {
            **balance,
            **{k: D['cycle'].get(c, {}).get(k, 0) for k in CYCLE_KEYS if 'cycle' in D},
            'country': c,
            'tag': tg,
            'gdp_start': e.get('_gdp0'),
            'gdp_end': e.get('gdp'),
            'm2_end': e.get('m2'),
            'm0_end': last_of(cc.get('m0') or cc.get('m0_est')),
            'debt_end': e.get('debt'),
            'treasury_end': e.get('treasury'),
            'trm_end': e.get('trm'),
            'deposits_end': e.get('deposits'),
            'loans_end': e.get('loans'),
            'bkcap_end': e.get('bkcap'),
            'base_rate': e.get('base_rate'),
            'lrate': last_of(cc.get('lrate')),
            'dep_rate': last_of(cc.get('dep_rate')),
            'grate': e.get('grate'),
            'infl': last_of(cc.get('infl')),
            'inc_share': e.get('inc_share'),
            'trust': e.get('trust'),
            'radical': e.get('radical'),
            'cover': e.get('cover'),
            'std': e.get('std'),
            'rate_src': e.get('rate_src'),
            'd_leak': e.get('_d_leak'),
            'd_gap': e.get('_d_gap'),
        })

    # Exchanges
    ex_out = []
    for ex_name, xd in (D.get('xend') or {}).items():
        ex_out.append({
            'exchange': ex_name,
            'total_to': r4(xd.get('_total')),
            'cap_g': r4(xd.get('cap_g')),
            **{k: r4(xd.get(k)) for k in CAP_KEYS},
            'heat': r4(xd.get('heat')),
            'nav': r4(xd.get('nav')),
            'to_s_g': r4(xd.get('to_s_g')),
            'to_e_g': r4(xd.get('to_e_g')),
            'to_b_g': r4(xd.get('to_b_g')),
            'to_f_g': r4(xd.get('to_f_g')),
            'f_prim_g': r4(xd.get('f_prim_g')),
            'f_sec_g': r4(xd.get('f_sec_g')),
            'to_fx_g': r4(xd.get('to_fx_g')),
            'to_e1_g': r4(xd.get('to_e1_g')),
            'to_e2_g': r4(xd.get('to_e2_g')),
            'to_e3_g': r4(xd.get('to_e3_g')),
            'to_e4_g': r4(xd.get('to_e4_g')),
            'spread_fund_turnover': r4(xd.get('fund_arb')),
            'bid_vol': r4(xd.get('bid_vol')),
            'ask_vol': r4(xd.get('ask_vol')),
            'freeze': xd.get('freeze'),
            'members': xd.get('members'),
            'foreign': xd.get('foreign'),
        })
    emit(['exchanges'], ex_out)

    # Anomalies & crises
    cr_counts = defaultdict(int)
    cb_loss_tot = 0.0
    for r in D.get('crises') or []:
        cr_counts[r[2]] += 1
        if r[5] is not None:
            cb_loss_tot += r[5]
    if 'cycle' in D:
        cr_counts = dict(D['cycle'].get('WORLD', {}))
        cb_loss_tot = cr_counts.pop('cb_loss', 0)
    for country, indices in D['gdp_outlier'].items():
        for i in indices:
            year, month = divmod(round(t[i] * 12), 12)
            emit(['gdp_outlier', country, f'{year}.{month+1:02}'], True)

    detail = D.get('audit_detail', {})
    for row in detail.get('sovereign_events', []):
        emit(['sovereign_event', row['country'], row['date'], row['event']], row)
    for row in detail.get('gaps', []):
        emit(['market_gap', row['country'], row['date']], row)
    for country, row in detail.get('other', D.get('leak', {})).items():
        emit(['other', country], {k: row.get(k) for k in ('other_pool', 'other_tr', 'last_at')})
    for row in detail.get('breaches', []):
        emit(['gold_point_breach', row['country'], row['date']], row)
    for name, row in detail.get('exchanges', {}).items():
        emit(['exchange_summary', name], row)
    for c, row in detail.get('opening', {}).items():
        emit(['opening', row['tag'], c], row)
    for c, row in detail.get('convertible', {}).items():
        emit(['gold_points', 'convertible', c], row)
    for i, row in enumerate(detail.get('debt_stress', [])):
        emit(['sovereign', i], row)
    for i, row in enumerate(detail.get('liquidity', [])):
        emit(['bank_liquidity', i], row)
    groups = defaultdict(list)
    for row in detail.get('liquidity', []):
        if row.get('calm') and (row.get('dep') or 0) > 0 and 'spread_pp' in row:
            groups[tuple(row['binding_reason'] or ['NONE'])].append(row)
    for reasons, rows in groups.items():
        # v35: gold-weight (x gpm) calm bank spread/rate aggregates when gpm is available.
        _cty_map = D.get('countries') if isinstance(D.get('countries'), dict) else {}
        gpm_of = lambda row: row.get('gpm') or (_cty_map.get(row.get('country')) or {}).get('gpm') or 1.0
        weight = sum(r['dep'] * gpm_of(r) for r in rows)
        emit(['calm_banks', '+'.join(reasons)], dict(books=len(rows), deposits=sum(r['dep'] for r in rows),
             **{k: sum(r[k]*r['dep']*gpm_of(r) for r in rows)/weight for k in ('drate', 'lrate', 'spread_pp')}))
    emit(['early_finance_houses'], {
        'before': 'mutual_funds', 'pop_units_class': 'U',
        'subscriptions': detail.get('subscriptions', []),
    })
    events = detail.get('failures', [])
    emit(['anomalies'], {
        'empty_slot_fail': sum(e.get('levels') == 0 for e in events)
                           if any(e.get('levels') is not None for e in events) else None,
        'low_dep_fail': sum(e['dep'] is not None and e['dep'] < 100 for e in events) if detail else None,
        'bank_failures': events,
        'crisis_counts': dict(cr_counts),
        'cb_loss_total': round(cb_loss_tot, 2),
        'top_crises': (D.get('crises') or [])[:30],
        'top_leak_countries': {k: v.get('last') for k, v in list((D.get('leak') or {}).items())[:10]},
    })

    # Save slices
    if saves:
        if saves.get('save_diff_start_end'):
            emit(['save_diff_start_end'], saves['save_diff_start_end'])
        for si, dt in enumerate(saves['dates']):
            w = saves['world']
            if saves.get('audit_slices'):
                tech, matrix = saves['audit_slices'][si]
                if tech:
                    emit(['tech_progress', dt], tech)
                if matrix:
                    emit(['policy_matrix', dt], matrix)
            emit(['class_portfolios', 'WORLD', dt], dict(world_portfolios(D, si), allocation_method='estimated'))
            if saves.get('fc_budget'):
                emit(['fc_budget_summary', dt], saves['fc_budget'][si])
            emit(['save_slice', dt], {
                'reconciliation': saves['reconciliation'][si],
                'world_own_sme': {k: v[si] for k, v in w['own_sme'].items()},
                'world_own_all': {k: v[si] for k, v in w['own_all'].items()},
                'world_construction': {
                    'private_count': w['const']['private_count'][si],
                    'government_count': w['const']['government_count'][si],
                    'total_left': w['const']['total_left'][si],
                    'total_speed': w['const']['total_speed'][si],
                    'by_owner_cnt': {k: v[si] for k, v in w['const']['by_owner_cnt'].items()},
                },
                'world_sectors': {sk: {fk: fv[si] for fk, fv in sd.items()} for sk, sd in w['sectors'].items()},
                'world_pops': {
                    'total_pop': w['pops_tot'][si],
                    'classes': {ck: {fk: fv[si] for fk, fv in cd.items()} for ck, cd in w['pops'].items()},
                },
                'world_key_techs': {tk: tv[si] for tk, tv in w['techs'].items()},
                'world_funds': {fk: fv[si] for fk, fv in w['funds'].items()},
            })

    # CPU profile
    if D.get('profile'):
        P = D['profile']
        emit(['cpu_profile'], {
            'meta': P.get('meta'),
            'sched_subsystems': P.get('sched_subsystems'),
            'fork_hotspots_top15': P.get('fork_hotspots'),
            'vanilla_top5_incl': P.get('vanilla_top5_incl'),
        })

    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return path


# ---------------------------------------------------------------------------------------------------------------------
# Adaptive Decimation & Budget Guard (< 4,000,000 bytes for Paseo)
# ---------------------------------------------------------------------------------------------------------------------

FLOW_CTY_KEYS = {'hl_u', 'hl_m', 'hl_l', 'hl_p', 'inc', 'exp'}
MAX_CTY_KEYS = {'panic', 'fx_crisis', 'co_distress', 'bk_over'}


def _decimate_array(arr, step, mode='last'):
    """Aggregate monthly array to every `step` months (3=quarterly, 12=annual) keeping index alignment."""
    if not isinstance(arr, list) or len(arr) <= step:
        return arr
    n = len(arr)
    out = [None] * n
    for start in range(0, n, step):
        end = min(n, start + step)
        vals = [x for x in arr[start:end] if x is not None and math.isfinite(x)]
        if not vals:
            continue
        pos = end - 1
        if mode == 'sum':
            out[pos] = r3(sum(vals))
        elif mode == 'max':
            out[pos] = max(vals)
        else:
            out[pos] = vals[-1]
    while out and out[-1] is None:
        out.pop()
    return out


def _decimate_country_dict(cc, step):
    out = {}
    for k, v in cc.items():
        if isinstance(v, list):
            mode = 'sum' if k in FLOW_CTY_KEYS else ('max' if k in MAX_CTY_KEYS else 'last')
            dec = _decimate_array(v, step, mode)
            if dec:
                out[k] = dec
        elif isinstance(v, dict):
            sub = {}
            for sk, sv in v.items():
                if isinstance(sv, list):
                    dec = _decimate_array(sv, step, 'last')
                    if dec:
                        sub[sk] = dec
                elif isinstance(sv, dict):
                    sub2 = {k2: _decimate_array(v2, step, 'last') for k2, v2 in sv.items() if isinstance(v2, list)}
                    sub2 = {k2: v2 for k2, v2 in sub2.items() if v2}
                    if sub2:
                        sub[sk] = sub2
            if sub:
                out[k] = sub
    return out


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


# ---------------------------------------------------------------------------------------------------------------------
# HTML / CSS / JS Self-Contained Dashboard (9 Logical Tabs)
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
.top-in{max-width:1280px;margin:0 auto;display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;justify-content:space-between}
.brand{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.brand h1{font:700 1.18rem/1.2 var(--disp);margin:0;letter-spacing:-.01em}
.brand .meta{font:11.8px var(--mono);color:var(--mut)}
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
main{max-width:1280px;margin:0 auto;padding:16px 20px 60px}

/* Traffic Light Strip */
.tl-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:10px;margin-bottom:12px}
.tl-card{background:var(--card);border:1px solid var(--rule);border-left:4px solid var(--mut);border-radius:var(--radius);padding:9px 12px;box-shadow:var(--shadow)}
.tl-card.ok{border-left-color:var(--ok)}.tl-card.warn{border-left-color:var(--warn)}.tl-card.bad{border-left-color:var(--bad)}.tl-card.info{border-left-color:var(--info)}
.tl-lbl{font:600 10.8px var(--body);text-transform:uppercase;letter-spacing:.05em;color:var(--mut)}
.tl-val{font:700 1.2rem/1.25 var(--mono);margin:2px 0;font-variant-numeric:tabular-nums}
.tl-card.ok .tl-val{color:var(--ok)}.tl-card.warn .tl-val{color:var(--warn)}.tl-card.bad .tl-val{color:var(--bad)}
.tl-sub{font-size:11.6px;color:var(--mut);line-height:1.35}

/* Tabs */
nav.tabs{display:flex;flex-wrap:wrap;gap:4px;border-bottom:1px solid var(--rule);margin-bottom:16px;padding-bottom:6px}
nav.tabs button{font:600 12.8px var(--body);padding:6px 11px;border:1px solid transparent;border-radius:6px;background:transparent;color:var(--mut);cursor:pointer}
nav.tabs button:hover{color:var(--fg);background:var(--chip)}
nav.tabs button.active{background:var(--fg);color:var(--bg)}
.panel{display:none}.panel.active{display:block}

/* Cards & Grids */
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-bottom:14px}
.grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-bottom:14px}
.grid4{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:14px}
@media (max-width:960px){.grid2,.grid3,.grid4{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--rule);border-radius:var(--radius);padding:13px 15px;margin-bottom:14px;box-shadow:var(--shadow)}
.card h2{font:700 1.1rem var(--disp);margin:0 0 4px}
.card h3{font:700 .95rem var(--body);margin:0 0 6px}
.lead{font-size:12.8px;color:var(--mut);margin:0 0 10px;max-width:90ch}

/* KPI row */
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin-bottom:12px}
.kpi{background:var(--bg);border:1px solid var(--rule);border-radius:6px;padding:8px 10px}
.kpi .kl{font-size:10.8px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em}
.kpi .kv{font:700 1.05rem var(--mono);margin-top:2px;font-variant-numeric:tabular-nums}
.kpi .ks{font-size:11.3px;color:var(--mut);margin-top:1px}
.badge{display:inline-block;font:600 11px var(--mono);padding:2px 7px;border-radius:4px}
.b-ok{background:var(--ok-bg);color:var(--ok)}.b-warn{background:var(--warn-bg);color:var(--warn)}.b-bad{background:var(--bad-bg);color:var(--bad)}.b-info{background:var(--info-bg);color:var(--info)}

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
table{border-collapse:collapse;width:100%;font-size:12.6px}
th,td{padding:5px 8px;border-bottom:1px solid var(--rule);text-align:left;vertical-align:top}
th{font:600 10.8px var(--body);text-transform:uppercase;letter-spacing:.04em;color:var(--mut);background:var(--bg);position:sticky;top:0}
td.n,th.n{font-family:var(--mono);text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr:hover td{background:var(--hover)}
code{font:.88em var(--mono);background:var(--chip);padding:1px 4px;border-radius:3px}

/* Horizontal bars */
.bar-row{display:grid;grid-template-columns:230px 1fr 130px;gap:10px;align-items:center;padding:5px 0;border-bottom:1px solid var(--grid);font-size:12.5px}
@media (max-width:720px){.bar-row{grid-template-columns:1fr}}
.bar-track{background:var(--grid);height:14px;border-radius:4px;overflow:hidden}
.bar-fill{height:100%;border-radius:4px}
.bar-fork{background:var(--s1)}.bar-psc{background:var(--s4)}.bar-van{background:var(--mut)}
.note{margin-top:8px;padding:7px 10px;border-left:3px solid var(--rule);background:var(--bg);border-radius:0 6px 6px 0;font-size:11.8px;color:var(--mut);line-height:1.45}
.note .formula{display:block;margin-top:3px;font:600 11.3px var(--mono);color:var(--fg)}
.prof-sub-h{margin:14px 0 6px;font:700 .95rem var(--body);color:var(--fg)}
.ref-lbl{fill:var(--bad);font:600 10px var(--mono)}

/* Sub-pills & stacked bar */
.subpills{display:flex;flex-wrap:wrap;gap:5px;margin-bottom:10px}
.subpills button{font:600 12px var(--body);padding:4px 10px;border-radius:999px;border:1px solid var(--rule);background:var(--chip);color:var(--fg);cursor:pointer}
.subpills button.active{background:var(--s1);color:#fff;border-color:var(--s1)}
.more-btn{margin-top:8px;font:600 12px var(--body);padding:5px 12px;border-radius:6px;border:1px solid var(--rule);background:var(--chip);color:var(--fg);cursor:pointer}
.more-btn:hover{border-color:var(--mut)}
tr.xrow[hidden]{display:none}
.empty{color:var(--mut);font-size:13px;padding:10px 0}
.sbar{display:flex;height:20px;border-radius:5px;overflow:hidden;background:var(--grid);margin:6px 0}
.sbar span{display:block;height:100%}
.tags-list{display:flex;flex-wrap:wrap;gap:4px;margin-top:4px}
"""

JS = r"""
const COLS=['--s1','--s2','--s3','--s4','--s5','--s6','--s7','--s8'];
let T, X0, X1;
let CUR='WORLD';
let CUR_TAB='epoch';
let CUR_ASSET='gold';
let CUR_XCH='';
let CUR_CRISIS_TYPE='all';
let CUR_PROF_VIEW='overview';
let CUR_RATE_METRIC='base_rate';
let CUR_FX_METRIC='strength';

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
const OWN_LABELS={
  manor_house:'Поместья (manor_house)',financial_district:'Финцентры (financial_district)',
  company:'Компании (company)',state:'Государство (state)',self_owned:'Самоуправление (self_owned)',
  other_building:'Прочие здания'
};
const SEC_LABELS={
  e1:'e1 · Добыча (mining)',e2:'e2 · Агро (agri/ranch/plant)',
  e3:'e3 · Пром (manufacturing)',e4:'e4 · Инфра (infra/trade/power)'
};
const CLS_LABELS={U:'U · Высший',M:'M · Средний',L:'L · Нижний',P:'P · Крестьяне'};

function fms(v){if(v==null||!isFinite(v))return '—';return Number(v).toFixed(2);}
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
function firstVal(arr){if(!arr)return null;for(let i=0;i<arr.length;i++)if(arr[i]!=null)return arr[i];return null;}
function sumArr(arr){if(!arr)return 0;let s=0;for(let i=0;i<arr.length;i++)if(arr[i]!=null&&isFinite(arr[i]))s+=arr[i];return s;}
function escH(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function kpiHtml(items){
  return items.map(k=>`<div class="kpi"><div class="kl">${k[0]}</div><div class="kv">${k[1]}</div><div class="ks">${k[2]||''}</div></div>`).join('');
}
function ptsFrom(arr,scale=1,tArr=null){
  const tv=tArr||T;
  if(!arr||!tv)return [];
  const out=[];
  for(let i=0;i<Math.min(tv.length,arr.length);i++){
    if(arr[i]!=null&&isFinite(arr[i]))out.push([tv[i],arr[i]*scale]);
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
function ratioPts(a,b,scale=1){
  if(!a||!b)return [];
  const out=[];
  for(let i=0;i<Math.min(T.length,a.length,b.length);i++){
    if(a[i]!=null&&b[i]!=null&&Math.abs(b[i])>1e-9)out.push([T[i],(a[i]/b[i])*scale]);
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

function drawChart(id,cfg){
  const el=document.getElementById(id);
  if(!el)return;
  const allSer=(cfg.series||[]).map((s,i)=>({name:s[0],pts:s[1]||[],col:COLS[i%8],hidden:false})).filter(s=>s.pts.length>0);
  if(!allSer.length){el.innerHTML='<div class="empty">Нет данных в этом прогоне для выбранного субъекта.</div>';return;}
  function renderSVG(){
    const ser=allSer.filter(s=>!s.hidden);
    const W=cfg.w||620,H=cfg.h||240,L=62,R=14,Top=12,B=26;
    let lo=Infinity,hi=-Infinity,x0=X0,x1=X1;
    ser.forEach(s=>s.pts.forEach(p=>{if(p[1]<lo)lo=p[1];if(p[1]>hi)hi=p[1];if(p[0]<x0)x0=Math.floor(p[0]);if(p[0]>x1)x1=Math.ceil(p[0]+0.08);}));
    (cfg.refLines||[]).forEach(rl=>{if(rl.val<lo)lo=rl.val;if(rl.val>hi)hi=rl.val;});
    if(!isFinite(lo)){lo=0;hi=1;}
    if(!cfg.freeY&&cfg.unit!=='×'&&cfg.unit!==''){if(lo>0)lo=0;if(hi<0)hi=0;}
    if(cfg.yMin!=null&&lo>cfg.yMin)lo=cfg.yMin;
    if(cfg.yMax!=null&&hi<cfg.yMax)hi=cfg.yMax;
    const n=nice(lo,hi);
    const spanX=(x1-x0)||1, spanY=(n.hi-n.lo)||1;
    const X=t=>L+(t-x0)/spanX*(W-L-R);
    const Y=v=>Top+(n.hi-v)/spanY*(H-Top-B);
    let s=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${escH(cfg.title||'')}">`;
    for(let v=n.lo;v<=n.hi+n.step*1e-4;v+=n.step){
      s+=`<line x1="${L}" x2="${W-R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" class="${Math.abs(v)<1e-9?'zl':'gl'}"/>`;
      s+=`<text x="${L-6}" y="${(Y(v)+3.5).toFixed(1)}" class="ax" text-anchor="end">${fx(v)}</text>`;
    }
    const yStep=x1-x0>24?5:(x1-x0>14?2:1);
    for(let y=x0;y<=x1;y+=yStep)s+=`<text x="${X(y).toFixed(1)}" y="${H-6}" class="ax" text-anchor="middle">${y}</text>`;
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
        d+=(prev!==null&&p[0]-prev<st*2.8?' L':' M')+X(p[0]).toFixed(1)+','+Y(p[1]).toFixed(1);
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
      const t=x0+((e.clientX-r.left)/r.width*W-L)/(W-L-R)*spanX;
      if(t<x0||t>x1){tip.hidden=true;return;}
      const xl=svg.querySelector('.xl');
      const rows=ser.map(sr=>{
        const p=sr.pts.reduce((a,b)=>Math.abs(b[0]-t)<Math.abs(a[0]-t)?b:a);
        if(Math.abs(p[0]-t)>Math.max(0.15,(sr.step||0.1)*0.75))return '';
        const key=id==='ch_real_gdp'?'WORLD':CUR;
        const spike=(id==='ch_real_gdp'||(id==='ch_ep_macro'&&sr.name.startsWith('ВВП')))
          && DATA.gdp_outlier[key]?.includes(T.indexOf(p[0]));
        return `<span style="color:var(${sr.col})">■</span> ${escH(sr.name)}: <b>${fx(p[1])}</b>${spike?' ⚠ gdp_outlier':''}`;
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

function wireExpandables(root){
  (root||document).querySelectorAll('button.more-btn').forEach(btn=>{
    if(btn.dataset.wired)return;
    btn.dataset.wired='1';
    btn.addEventListener('click',()=>{
      const tb=btn.previousElementSibling.querySelector('tbody');
      if(!tb)return;
      const expanded=btn.dataset.open==='1';
      tb.querySelectorAll('tr.xrow').forEach(tr=>{tr.hidden=expanded;});
      btn.dataset.open=expanded?'0':'1';
      btn.textContent=expanded?`Показать все (${btn.dataset.tot})`:'Свернуть до топ-15';
    });
  });
}

function getScopeLabel(){return CUR==='WORLD'?'Мир':(DATA.tags[CUR]?`${CUR} (${DATA.tags[CUR]})`:CUR);}
function getSaveCountry(){
  if(!DATA.saves||CUR==='WORLD')return null;
  if(DATA.saves.latest[CUR])return DATA.saves.latest[CUR];
  const tg=DATA.tags[CUR];
  if(tg&&DATA.saves.tag_index&&DATA.saves.tag_index[tg])return DATA.saves.latest[DATA.saves.tag_index[tg]];
  if(tg&&DATA.saves.latest[tg])return DATA.saves.latest[tg];
  return null;
}
function getSaveCountrySeries(){
  if(!DATA.saves||CUR==='WORLD')return null;
  if(DATA.saves.series&&DATA.saves.series[CUR])return DATA.saves.series[CUR];
  const tg=DATA.tags[CUR];
  if(tg&&DATA.saves.tag_index&&DATA.saves.series[DATA.saves.tag_index[tg]])return DATA.saves.series[DATA.saves.tag_index[tg]];
  return null;
}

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

  const tagMap={};
  DATA.countries.forEach(c=>{const t=DATA.tags[c];if(t&&!tagMap[t])tagMap[t]=c;});
  const qlist=[{id:'WORLD',lbl:'Мир'}];
  DATA.countries.slice(0,8).forEach(c=>{qlist.push({id:c,lbl:DATA.tags[c]||c.slice(0,8)});});
  const swi=tagMap['SWI'];
  if(swi&&!qlist.some(x=>x.id===swi))qlist.push({id:swi,lbl:'SWI ★'});
  chips.innerHTML=qlist.map(q=>`<button type="button" class="chip" data-id="${escH(q.id)}" aria-pressed="${q.id===CUR}">${escH(q.lbl)}</button>`).join('');
  chips.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>selectCountry(b.dataset.id)));
}

function selectCountry(id){
  CUR=id;
  const inp=document.getElementById('ctySearch');
  inp.value=id==='WORLD'?'Мир (все страны)':(DATA.tags[id]?`${DATA.tags[id]} — ${id}`:id);
  document.querySelectorAll('#quickChips button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.id===id));
  renderActiveTab();
}

function renderActiveTab(){
  if(CUR_TAB==='epoch')renderEpoch();
  else if(CUR_TAB==='prod')renderProd();
  else if(CUR_TAB==='pops')renderPops();
  else if(CUR_TAB==='markets')renderMarkets();
  else if(CUR_TAB==='money')renderMoney();
  else if(CUR_TAB==='banks')renderBanks();
  else if(CUR_TAB==='intl')renderIntl();
  else if(CUR_TAB==='crises')renderCrises();
  else if(CUR_TAB==='checks')renderChecks();
}

// =========================================================================
// TAB 1: ЭПОХА
// =========================================================================
function renderEpoch(){
  const lbl=getScopeLabel(), S=DATA.S, M=1e-6;
  document.getElementById('epochTitle').textContent='1. Эпоха: итоги периода и переломные моменты — '+lbl;
  const isW=(CUR==='WORLD'), cc=isW?{}:(DATA.C[CUR]||{}), e=isW?{}:(DATA.end[CUR]||{});

  drawChart('ch_real_gdp',{title:'ВВП мира',unit:'индекс',freeY:true,series:[
    ['Номинальный',ptsFrom(DATA.indices.nominal_gdp_index)],
    ['Реальный',ptsFrom(DATA.indices.real_gdp_index)]
  ]});
  if(isW){
    const g0=firstVal(S['a.gdp']), g1=lastVal(S['a.gdp']);
    const m20=firstVal(S['w.m2']||S['a.m2']), m21=lastVal(S['w.m2']||S['a.m2']);
    const m01=lastVal(S['w.m0']);
    const d1=lastVal(S['a.debt']), dep1=lastVal(S['w.deposits']||S['a.deposits']), ln1=lastVal(S['w.loans']||S['a.loans']);
    const inf1=lastVal(S['a.infl_w']), r1=lastVal(S['a.real_w']), tr1=lastVal(S['a.trust_w']);
    const vel1=(g1&&m21)?(g1/m21):null;
    document.getElementById('epochKpis').innerHTML=kpiHtml([
      ['ВВП мира',fm(g1),g0?`старт ${fm(g0)} (${fpct((g1-g0)/g0)})`:''],
      ['M2 / M0 мира',fm(m21)+' / '+fm(m01),m20?`M2 Δ ${fpct((m21-m20)/m20)} · V=${fx(vel1)}`:''],
      ['Вклады / Кредиты',fm(dep1)+' / '+fm(ln1),dep1?`L/D = ${fpct((ln1||0)/dep1)}`:''],
      ['Госдолг мира',fm(d1),g1?fpct((d1||0)/g1)+' ВВП':''],
      ['CPI / Реальная ставка',fpct(inf1,2)+' / '+fpct(r1,2),'взвешено по ВВП / банкам'],
      ['Доверие / Шоки',fx(tr1)+' / '+DATA.crisis_count,'порог ускорения при дефолте 0,65'],
    ]);
    drawChart('ch_ep_macro',{title:'ВВП, денежная масса M2 и госдолг мира, млн',unit:'млн',series:[
      ['ВВП мира',ptsFrom(S['a.gdp'],M)],['M2 мира',ptsFrom(S['w.m2']||S['a.m2'],M)],
      ['Кредиты мира',ptsFrom(S['w.loans']||S['a.loans'],M)],['Госдолг мира',ptsFrom(S['a.debt'],M)]
    ]});
    drawChart('ch_ep_depth',{title:'Скорость денег V = GDP/M2 и инфляция CPI, %',unit:'× / %',freeY:true,series:[
      ['Скорость V (GDP/M2)',ptsFrom(S['a.vel_w'],1)],['Инфляция CPI (%)',ptsFrom(S['a.infl_w'],100)],
      ['Доверие ×10',ptsFrom(S['a.trust_w'],10)]
    ]});
  }else{
    const g0=e._gdp0||firstVal(cc.gdp), g1=e.gdp||lastVal(cc.gdp);
    const m21=e.m2||lastVal(cc.m2), m01=lastVal(cc.m0||cc.m0_est);
    const d1=e.debt||lastVal(cc.debt), dep1=e.deposits||lastVal(cc.deposits), ln1=e.loans||lastVal(cc.loans);
    const inf1=lastVal(cc.infl), lr1=lastVal(cc.lrate), inc1=e.inc_share;
    document.getElementById('epochKpis').innerHTML=kpiHtml([
      ['ВВП',fm(g1),g0?`старт ${fm(g0)} (${fpct((g1-g0)/g0)})`:''],
      ['M2 / M0',fm(m21)+' / '+fm(m01),g1&&m21?`V = ${fx(g1/m21)}`:''],
      ['Вклады / Кредиты',fm(dep1)+' / '+fm(ln1),dep1?`L/D = ${fpct((ln1||0)/dep1)}`:''],
      ['Госдолг / Казна',fm(d1)+' / '+fm(e.treasury),g1?fpct((d1||0)/g1)+' ВВП':''],
      ['Кредит. ставка / CPI',fpct(lr1,2)+' / '+fpct(inf1,2),inc1!=null?`Акц. МСБ: ${fpct(inc1,1)}`:''],
      ['Доверие / Радикалы',fx(e.trust)+' / '+fpct(e.radical,1),DATA.std_labels[Math.round(e.std||0)]||''],
    ]);
    drawChart('ch_ep_macro',{title:`ВВП, M2, кредиты и госдолг — ${CUR}, млн`,unit:'млн',series:[
      ['ВВП',ptsFrom(cc.gdp,M)],['M2',ptsFrom(cc.m2,M)],
      ['Кредиты',ptsFrom(cc.loans,M)],['Госдолг',ptsFrom(cc.debt,M)]
    ]});
    drawChart('ch_ep_depth',{title:`Скорость V = GDP/M2 и инфляция — ${CUR}`,unit:'× / %',freeY:true,series:[
      ['Скорость V (GDP/M2)',ratioPts(cc.gdp,cc.m2,1)],['Инфляция CPI (%)',ptsFrom(cc.infl,100)],
      ['Доля акционирования (%)',ptsFrom(cc.inc_share,100)]
    ]});
  }

  // Save-based Reforms & Techs snapshot card
  const refEl=document.getElementById('epochReforms');
  if(refEl){
    if(!DATA.saves){
      refEl.innerHTML='<div class="empty">Сейвы не подключены (передайте <code>--saves saves/</code> для среза законов, технологий и собственности).</div>';
    }else if(isW){
      const si=DATA.saves.count-1, w=DATA.saves.world, dt=DATA.saves.dates[si];
      const tRows=Object.entries(w.techs||{}).filter(([,v])=>v[si]>0).sort((a,b)=>b[1][si]-a[1][si]);
      const lRows=Object.entries(w.laws||{}).filter(([,v])=>v[si]>0).sort((a,b)=>b[1][si]-a[1][si]);
      refEl.innerHTML=`<p class="lead">Срез сейва <b>${escH(dt)}</b> (всего снимков: ${DATA.saves.count}). Число стран с ключевыми технологиями модернизации и экономическими/денежными законами:</p>
        <div class="grid2">
          <div><h3>Ключевые технологии (стран)</h3><div class="tags-list">${tRows.map(([k,v])=>`<span class="badge b-info">${escH(k)}: ${v[si]}</span>`).join('')||'<span class="empty">—</span>'}</div></div>
          <div><h3>Ключевые законы (стран)</h3><div class="tags-list">${lRows.slice(0,16).map(([k,v])=>`<span class="badge b-ok">${escH(k.replace(/^law_/,''))}: ${v[si]}</span>`).join('')||'<span class="empty">—</span>'}</div></div>
        </div>`;
    }else{
      const sc=getSaveCountry();
      if(!sc||!sc.laws){refEl.innerHTML=`<div class="empty">Нет данных о законах/технологиях для ${escH(CUR)} в сейве.</div>`;}
      else{
        const dt=DATA.saves.dates[DATA.saves.count-1];
        refEl.innerHTML=`<p class="lead">Срез сейва <b>${escH(dt)}</b> для <b>${escH(CUR)}</b> (всего открыто технологий: <b>${sc.laws.ntech}</b>):</p>
          <div class="tags-list">
            ${(sc.laws.econ||[]).map(x=>`<span class="badge b-ok">Экон: ${escH(x.replace(/^law_/,''))}</span>`).join('')}
            ${(sc.laws.land||[]).map(x=>`<span class="badge b-warn">Земля: ${escH(x.replace(/^law_/,''))}</span>`).join('')}
            ${(sc.laws.mon||[]).map(x=>`<span class="badge b-info">Деньги: ${escH(x.replace(/^law_/,''))}</span>`).join('')}
          </div>
          <div class="tags-list" style="margin-top:8px">
            ${(sc.laws.techs||[]).map(x=>`<span class="badge b-info">${escH(x)}</span>`).join('')||'<span class="empty">Ключевые фин. технологии пока не изучены</span>'}
          </div>`;
      }
    }
  }
}

// =========================================================================
// TAB 2: ПРОИЗВОДСТВО И СОБСТВЕННОСТЬ
// =========================================================================
function renderProd(){
  const lbl=getScopeLabel(), S=DATA.S, isW=(CUR==='WORLD');
  const cc=isW?{}:(DATA.C[CUR]||{}), e=isW?{}:(DATA.end[CUR]||{});
  document.getElementById('prodTitle').textContent='2. Производство, 4 сектора (e1..e4), собственность и стройка — '+lbl;

  const saves=DATA.saves;
  const kpis=[];
  if(isW){
    const incW=lastVal(S['a.inc_share_w']);
    const eTot=lastVal(S['x.to_e_g']);
    kpis.push(['Акционирование МСБ (inc_share)',incW!=null?fpct(incW,1):'нет в логе',DATA.has_inc_share?'EFW|all (взв. по ВВП)':'старый лог (до 27d4759e)']);
    kpis.push(['Оборот 2-го эшелона (to_e_g)',fm(eTot),'последний месяц, зол.']);
    if(saves){
      const si=saves.count-1, osme=saves.world.own_sme, cw=saves.world.const;
      const totSme=osme.total[si]||1;
      kpis.push(['Уровни МСБ (e1..e4)',fm(totSme),`сейв ${saves.dates[si]}`]);
      kpis.push(['Поместья / Финцентры',fpct((osme.manor_house[si]||0)/totSme)+' / '+fpct((osme.financial_district[si]||0)/totSme),'доля в 4 секторах']);
      kpis.push(['Компании / Гос. / Самоупр.',fpct((osme.company[si]||0)/totSme)+' / '+fpct((osme.state[si]||0)/totSme)+' / '+fpct((osme.self_owned[si]||0)/totSme),'доля в 4 секторах']);
      kpis.push(['Очередь стройки (част. / гос.)',`${cw.private_count[si]} / ${cw.government_count[si]}`,`скорость ${fx(cw.total_speed[si])}`]);
    }
  }else{
    kpis.push(['Акционирование МСБ (inc_share)',e.inc_share!=null?fpct(e.inc_share,1):'нет в логе',DATA.has_inc_share?'EFW|all':'старый лог']);
    kpis.push(['Уровни гос. / част. (EFW)',`${fx(lastVal(cc.govlv))} / ${fx(lastVal(cc.privlv))}`,'из ежемесячного лога']);
    const sc=getSaveCountry();
    if(sc&&sc.own_sme){
      const totSme=sc.own_sme.total||1;
      kpis.push(['Уровни МСБ (сейв)',fm(totSme),`сейв ${saves.dates[saves.count-1]}`]);
      kpis.push(['Поместья / Финцентры',fpct((sc.own_sme.manor_house||0)/totSme)+' / '+fpct((sc.own_sme.financial_district||0)/totSme),'доля в 4 секторах']);
      kpis.push(['Компании / Гос.',fpct((sc.own_sme.company||0)/totSme)+' / '+fpct((sc.own_sme.state||0)/totSme),'доля в 4 секторах']);
      if(sc.const)kpis.push(['Очередь стройки (част. / гос.)',`${sc.const.priv} / ${sc.const.gov}`,`скорость ${fx(sc.const.spd)}`]);
    }
  }
  document.getElementById('prodKpis').innerHTML=kpiHtml(kpis);

  // Chart 1: Incorporation share & 2nd-tier sector turnovers (e1..e4)
  if(isW){
    const serE=[];
    if(DATA.has_e_to_g){
      serE.push(['e1 Добыча',ptsFrom(S['x.to_e1_g'],1e-3)],['e2 Агро',ptsFrom(S['x.to_e2_g'],1e-3)],
                ['e3 Пром',ptsFrom(S['x.to_e3_g'],1e-3)],['e4 Инфра',ptsFrom(S['x.to_e4_g'],1e-3)]);
    }else{
      serE.push(['Всего 2-й эшелон (to_e_g)',ptsFrom(S['x.to_e_g'],1e-3)]);
    }
    drawChart('ch_prod_eto',{title:'Оборот 2-го эшелона (e1..e4) на всех биржах, тыс. зол.',unit:'тыс. зол.',series:serE});
    const serInc=[];
    if(DATA.has_inc_share)serInc.push(['Мир (взв. по ВВП)',ptsFrom(S['a.inc_share_w'],100)]);
    DATA.big.slice(0,4).forEach(c=>{if((DATA.C[c]||{}).inc_share)serInc.push([c,ptsFrom(DATA.C[c].inc_share,100)]);});
    drawChart('ch_prod_inc',{title:'Доля акционирования МСБ (inc_share, 0–70%), %',unit:'%',yMin:0,yMax:70,series:serInc});
  }else{
    const x=DATA.X[CUR]||{};
    const serE=[];
    if(x.to_e1_g||x.to_e2_g||x.to_e3_g||x.to_e4_g){
      serE.push(['e1 Добыча',ptsFrom(x.to_e1_g,1e-3)],['e2 Агро',ptsFrom(x.to_e2_g,1e-3)],
                ['e3 Пром',ptsFrom(x.to_e3_g,1e-3)],['e4 Инфра',ptsFrom(x.to_e4_g,1e-3)]);
    }else if(x.to_e_g){
      serE.push(['Всего 2-й эшелон (to_e_g)',ptsFrom(x.to_e_g,1e-3)]);
    }
    drawChart('ch_prod_eto',{title:`Оборот 2-го эшелона (e1..e4) на бирже ${CUR}, тыс. зол.`,unit:'тыс. зол.',series:serE});
    const serInc=cc.inc_share?[['inc_share (%)',ptsFrom(cc.inc_share,100)]]:[];
    drawChart('ch_prod_inc',{title:`Доля акционирования МСБ (inc_share) — ${CUR}, %`,unit:'%',yMin:0,yMax:70,series:serInc});
  }

  // Ownership & Construction from saves
  const ownEl=document.getElementById('prodOwnBox');
  const ownDynEl=document.getElementById('prodOwnDynBox');
  const secEl=document.getElementById('prodSecBox');
  const conEl=document.getElementById('prodConstBox');

  if(!saves){
    const msg='<div class="empty">Сейвы не подключены. Передайте <code>--saves saves/</code> или положите <code>*.v3</code> в <code>&lt;run_dir&gt;/saves/</code>.</div>';
    ownEl.innerHTML=msg; secEl.innerHTML=msg; conEl.innerHTML=msg;
    if(ownDynEl)ownDynEl.innerHTML='';
    return;
  }

  const si=saves.count-1, dt=saves.dates[si];
  const sc=isW?null:getSaveCountry();
  const scSer=isW?null:getSaveCountrySeries();
  const ownCols=['--s4','--s1','--s3','--s5','--s7','--mut'];
  const ownKeys=['manor_house','financial_district','company','state','self_owned','other_building'];

  // Stacked bar + table of ownership
  const osme=isW?Object.fromEntries(ownKeys.concat(['total']).map(k=>[k,saves.world.own_sme[k][si]])):((sc&&sc.own_sme)||{});
  const oall=isW?Object.fromEntries(ownKeys.concat(['total']).map(k=>[k,saves.world.own_all[k][si]])):((sc&&sc.own_all)||{});
  const totS=osme.total||0, totA=oall.total||0;
  let bar='<div class="sbar">';
  ownKeys.forEach((k,i)=>{
    const w=totS>0?(100*(osme[k]||0)/totS):0;
    if(w>0.2)bar+=`<span style="width:${w.toFixed(2)}%;background:var(${ownCols[i]})" title="${escH(OWN_LABELS[k])}: ${w.toFixed(1)}%"></span>`;
  });
  bar+='</div>';
  let oTbl=`<p class="lead">Срез сейва <b>${escH(dt)}</b> (сверка: diff = <b>${saves.reconciliation[si].diff}</b>). База МСБ исключает натуральное хоз-во и непроизводственные здания.</p>${bar}<div class="tw"><table><thead><tr><th>Владелец</th><th class="n">Уровни МСБ (e1..e4)</th><th class="n">Доля МСБ</th><th class="n">Все здания</th><th class="n">Доля всех</th></tr></thead><tbody>`;
  ownKeys.forEach((k,i)=>{
    const vs=osme[k]||0, va=oall[k]||0;
    if(vs===0&&va===0)return;
    oTbl+=`<tr><td><span style="color:var(${ownCols[i]})">■</span> ${escH(OWN_LABELS[k]||k)}</td><td class="n">${fm(vs)}</td><td class="n">${totS?fpct(vs/totS,1):'—'}</td><td class="n">${fm(va)}</td><td class="n">${totA?fpct(va/totA,1):'—'}</td></tr>`;
  });
  oTbl+=`<tr><td><b>Итого</b></td><td class="n"><b>${fm(totS)}</b></td><td class="n">100%</td><td class="n"><b>${fm(totA)}</b></td><td class="n">100%</td></tr></tbody></table></div>`;
  if(saves.count===1){
    oTbl+=`<div class="note" style="margin-top:8px">Передан 1 срез сейва (<b>${escH(dt)}</b>). Для временных графиков динамики собственности МСБ и сжатия <code>subsistence</code> по годам передайте &ge; 2 сейвов (например, <code>-SnapshotEveryYears 2 -FetchSaves</code>).</div>`;
  }
  ownEl.innerHTML=oTbl;

  // Multi-year ownership dynamics (levels + %) and dedicated subsistence chart
  if(ownDynEl){
    const wSub=saves.world.own_sub;
    if(saves.count>=2){
      const srcO=isW?saves.world.own_sme:(scSer?scSer.own_sme:null);
      const dt0=saves.dates[0];
      let subSummary='';
      if(wSub&&wSub.total&&wSub.total.length>=2){
        const mh0=wSub.manor_house[0]||0, mh1=wSub.manor_house[si]||0;
        const sf0=wSub.self_owned[0]||0, sf1=wSub.self_owned[si]||0;
        const tt0=wSub.total[0]||0, tt1=wSub.total[si]||0;
        const mhD=mh0>0?(((mh1-mh0)/mh0)*100):null;
        const sfD=sf0>0?(((sf1-sf0)/sf0)*100):null;
        subSummary=`<p class="lead">Срез <b>${escH(dt0)} &rarr; ${escH(dt)}</b> (${saves.count} снимков, Мир): поместья в <code>subsistence</code> <b>${fm(mh0)} &rarr; ${fm(mh1)}</b>${mhD!=null?` (${mhD>=0?'+':''}${mhD.toFixed(1)}%)`:''}, свободные крестьяне <code>self_owned</code> <b>${fm(sf0)} &rarr; ${fm(sf1)}</b>${sfD!=null?` (${sfD>=0?'+':''}${sfD.toFixed(1)}%)`:''}, всего <b>${fm(tt0)} &rarr; ${fm(tt1)}</b>.</p>`;
      }
      ownDynEl.innerHTML=`
        <div class="grid2">
          <div class="card">
            <h3>Динамика рыночной собственности МСБ (e1..e4) по годам — уровни (${escH(lbl)})</h3>
            <div id="ch_prod_own_ts" class="chart"></div>
            <div class="note">Поместья (<code>manor_house</code>), финцентры (<code>financial_district</code>), компании (<code>company</code>), государство (<code>state</code>), самоуправление (<code>self_owned</code>) по ${saves.count} срезам сейвов (${escH(dt0)}–${escH(dt)}).</div>
          </div>
          <div class="card">
            <h3>Динамика рыночной собственности МСБ (e1..e4) по годам — доли (%) (${escH(lbl)})</h3>
            <div id="ch_prod_own_pct" class="chart"></div>
            <div class="note">Нормированная структура владения 4 рыночными секторами <code>e1..e4</code> (в % от суммарных уровней МСБ на дату каждого сейва).</div>
          </div>
        </div>
        <div class="card">
          <h3>Натуральное хозяйство (<code>subsistence</code>): поместья (<code>manor_house</code>) vs свободные крестьяне (<code>self_owned</code>)${isW?'':' — Мир'}</h3>
          ${subSummary}
          <div id="ch_prod_sub_ts" class="chart"></div>
          <div class="note">Источник: <code>ownership.world.by_sector.subsistence</code> по ${saves.count} срезам сейвов. Показывает сжатие феодального натурального хозяйства и переход земли к свободным крестьянам или рыночным секторам.</div>
        </div>`;
      if(srcO){
        const own5=[
          ['Поместья (manor_house)','manor_house'],
          ['Финцентры (financial_district)','financial_district'],
          ['Компании (company)','company'],
          ['Государство (state)','state'],
          ['Самоуправление (self_owned)','self_owned'],
        ];
        drawChart('ch_prod_own_ts',{
          title:`Собственность МСБ e1..e4 (${lbl}), уровни`,unit:'ур.',
          series:own5.map(([nm,k])=>[nm,ptsFrom(srcO[k],1,saves.t)])
        });
        const pctArr=(k)=>saves.t.map((_,i)=>{
          const tot=(srcO.total&&srcO.total[i])||0;
          return tot>0?(100*(srcO[k][i]||0)/tot):null;
        });
        drawChart('ch_prod_own_pct',{
          title:`Доли собственности МСБ e1..e4 (${lbl}), %`,unit:'%',yMin:0,yMax:100,
          series:own5.map(([nm,k])=>[nm,ptsFrom(pctArr(k),1,saves.t)])
        });
      }else{
        document.getElementById('ch_prod_own_ts').innerHTML='<div class="empty">Нет мульти-срезового ряда собственности для этой страны (страна вне когорты).</div>';
        document.getElementById('ch_prod_own_pct').innerHTML='<div class="empty">Нет мульти-срезового ряда собственности для этой страны (страна вне когорты).</div>';
      }
      if(wSub&&wSub.total&&wSub.total.some(v=>v>0)){
        drawChart('ch_prod_sub_ts',{
          title:`Натуральное хозяйство (subsistence): поместья vs свободные крестьяне, уровни`,unit:'ур.',
          series:[
            ['Поместья (manor_house)',ptsFrom(wSub.manor_house,1,saves.t)],
            ['Свободные крестьяне (self_owned)',ptsFrom(wSub.self_owned,1,saves.t)],
            ['Всего subsistence',ptsFrom(wSub.total,1,saves.t)]
          ]
        });
      }else{
        document.getElementById('ch_prod_sub_ts').innerHTML='<div class="empty">Нет данных <code>subsistence</code> в срезах сейвов.</div>';
      }
    }else if(wSub&&wSub.total&&(wSub.total[si]||0)>0){
      const mh=wSub.manor_house[si]||0, sf=wSub.self_owned[si]||0, tt=wSub.total[si]||1;
      const wMh=100*mh/tt, wSf=100*sf/tt;
      ownDynEl.innerHTML=`<div class="card"><h3>Натуральное хозяйство (<code>subsistence</code>) на ${escH(dt)} (Мир)</h3>
        <p class="lead">Всего уровней <code>subsistence</code>: <b>${fm(tt)}</b> — поместья (<code>manor_house</code>): <b>${fm(mh)}</b> (${wMh.toFixed(1)}%), свободные крестьяне (<code>self_owned</code>): <b>${fm(sf)}</b> (${wSf.toFixed(1)}%).</p>
        <div class="sbar"><span style="width:${wMh.toFixed(2)}%;background:var(--s4)" title="Поместья: ${wMh.toFixed(1)}%"></span><span style="width:${wSf.toFixed(2)}%;background:var(--s7)" title="Свободные крестьяне: ${wSf.toFixed(1)}%"></span></div>
        <div class="note" style="margin-top:8px">Передан 1 срез сейва — для динамики сжатия <code>subsistence</code> по годам передайте &ge; 2 сейвов.</div></div>`;
    }else{
      ownDynEl.innerHTML='';
    }
  }

  // 4 Sectors table (levels, active, profit, dividends, mod_vars)
  let sTbl='<div class="tw"><table><thead><tr><th>Сектор</th><th class="n">Уровни</th><th class="n">Активных</th><th class="n">Прибыль (после рез.)</th><th class="n">Дивиденды</th>'+(isW?'<th class="n">Продажи</th>':'<th class="n">Цена sec_px</th>')+'</tr></thead><tbody>';
  ['e1','e2','e3','e4'].forEach((sk,idxS)=>{
    if(isW){
      const d=saves.world.sectors[sk];
      sTbl+=`<tr><td><b>${escH(SEC_LABELS[sk])}</b></td><td class="n">${fm(d.levels[si])}</td><td class="n">${fm(d.active[si])}</td><td class="n">${fm(d.profit[si])}</td><td class="n">${fm(d.div[si])}</td><td class="n">${fm(d.sales[si])}</td></tr>`;
    }else{
      const d=(sc&&sc.sec&&sc.sec[sk])||{};
      const px=sc&&sc.mv?sc.mv['zz_ef_sec_px_e'+(idxS+1)]:null;
      sTbl+=`<tr><td><b>${escH(SEC_LABELS[sk])}</b></td><td class="n">${fm(d.lv)}</td><td class="n">${fm(d.act)}</td><td class="n">${fm(d.prof)}</td><td class="n">${fm(d.div)}</td><td class="n">${px!=null?fx(px):'—'}</td></tr>`;
    }
  });
  sTbl+='</tbody></table></div>';
  if(saves.count>1){sTbl+='<div id="ch_prod_sec_ts" class="chart" style="margin-top:10px"></div>';}
  secEl.innerHTML=sTbl;
  if(saves.count>1){
    const sSer=isW
      ?['e1','e2','e3','e4'].map(k=>[SEC_LABELS[k],ptsFrom(saves.world.sectors[k].levels,1,saves.t)])
      :(scSer?['e1','e2','e3','e4'].map(k=>[SEC_LABELS[k],ptsFrom(scSer.sec_lv[k],1,saves.t)]):[]);
    drawChart('ch_prod_sec_ts',{title:`Уровни 4 секторов e1..e4 (${lbl})`,unit:'ур.',series:sSer});
  }

  // Construction queues (who actually builds)
  if(isW){
    const cw=saves.world.const;
    let cHtml=`<p class="lead">Активные очереди строительства на <b>${escH(dt)}</b>: частных <b>${cw.private_count[si]}</b>, гос. <b>${cw.government_count[si]}</b>, суммарная скорость <b>${fx(cw.total_speed[si])}</b>, остаток <b>${fm(cw.total_left[si])}</b>.</p>`;
    cHtml+='<div class="tw"><table><thead><tr><th>Ожидаемый владелец стройки</th><th class="n">Проектов</th><th class="n">Скорость</th></tr></thead><tbody>';
    Object.keys(cw.by_owner_cnt).forEach(k=>{
      const cnt=cw.by_owner_cnt[k][si]||0, spd=cw.by_owner_spd[k][si]||0;
      if(cnt===0&&spd===0)return;
      cHtml+=`<tr><td>${escH(OWN_LABELS[k]||k)}</td><td class="n">${cnt}</td><td class="n">${fx(spd)}</td></tr>`;
    });
    cHtml+='</tbody></table></div>';
    if(saves.count>1)cHtml+='<div id="ch_prod_con_ts" class="chart" style="margin-top:10px"></div>';
    conEl.innerHTML=cHtml;
    if(saves.count>1){
      drawChart('ch_prod_con_ts',{title:'Кто строит: проекты в очереди по владельцам',unit:'шт.',series:[
        ['Поместья',ptsFrom(cw.by_owner_cnt.manor_house,1,saves.t)],
        ['Финцентры',ptsFrom(cw.by_owner_cnt.financial_district,1,saves.t)],
        ['Компании',ptsFrom(cw.by_owner_cnt.company,1,saves.t)],
        ['Государство',ptsFrom(cw.by_owner_cnt.state,1,saves.t)]
      ]});
    }
  }else{
    const c=sc&&sc.const;
    if(!c){conEl.innerHTML='<div class="empty">Нет активных очередей строительства в сейве для этой страны.</div>';}
    else{
      let cHtml=`<p class="lead">Очереди <b>${escH(CUR)}</b> (${escH(dt)}): частных <b>${c.priv}</b>, гос. <b>${c.gov}</b>, скорость <b>${fx(c.spd)}</b>, остаток <b>${fm(c.left)}</b>.</p>`;
      const bo=c.by_own||{};
      cHtml+='<div class="tw"><table><thead><tr><th>Ожидаемый владелец</th><th class="n">Проектов</th></tr></thead><tbody>'+
        Object.entries(bo).map(([k,v])=>`<tr><td>${escH(OWN_LABELS[k]||k)}</td><td class="n">${v}</td></tr>`).join('')+'</tbody></table></div>';
      conEl.innerHTML=cHtml;
    }
  }
}

// =========================================================================
// TAB 3: НАСЕЛЕНИЕ И 4 КЛАССА (U/M/L/P)
// =========================================================================
function renderPops(){
  const lbl=getScopeLabel(), S=DATA.S, M=1e-6, isW=(CUR==='WORLD');
  const cc=isW?{}:(DATA.C[CUR]||{}), e=isW?{}:(DATA.end[CUR]||{});
  document.getElementById('popsTitle').textContent='3. Население, 4 класса (U / M / L / P), сбережения и доступ к рынку — '+lbl;

  const saves=DATA.saves;
  const sc=isW?null:getSaveCountry();
  const hlU=isW?S['hl.u']:cc.hl_u, hlM=isW?S['hl.m']:cc.hl_m, hlL=isW?S['hl.l']:cc.hl_l, hlP=isW?S['hl.p']:cc.hl_p;
  const sav=isW?lastVal(S['a.savings']):e.savings;
  const dep=isW?lastVal(S['a.deposits']):e.deposits;
  const popm=isW?lastVal(S['a.popm']):e.popm;
  const m0=isW?lastVal(S['w.m0']):lastVal(cc.m0||cc.m0_est);

  const kpis=[
    ['Сбережения',fm(sav),'наличные + вклады'],
    ['Вклады населения',fm(dep),sav?fpct((dep||0)/sav)+' сбер.':''],
    ['Кубышка (металл)',fm(popm),'физический Au+Ag'],
    ['Наличные (M0)',fm(m0),'на руках населения'],
    ['Потери классов (U/M/L/P)',fm(sumArr(hlU)+sumArr(hlM)+sumArr(hlL)+sumArr(hlP)),'add_pop_wealth за прогон'],
  ];
  const range=isW&&saves?[0,saves.count-1]:(sc&&sc.pop_range);
  const [lo,hi]=range||[0,0];
  const compare=lo!==hi;
  const period=range?(compare?saves.dates[lo]+' → ':'')+saves.dates[hi]:'';
  function pair(first,last,format){
    return (compare?format(first)+' → ':'')+format(last);
  }
  if(range){
    const first=isW?saves.world.pops_tot[lo]:sc.pop_first?.tot;
    const last=isW?saves.world.pops_tot[hi]:sc.pops.tot;
    kpis.unshift(['Население (сейвы)',pair(first,last,fm),period]);
  }
  document.getElementById('popsKpis').innerHTML=kpiHtml(kpis);

  // 4-class table from save
  const clsEl=document.getElementById('popsClassBox');
  if(!saves){
    clsEl.innerHTML='<div class="empty">Сейвы не подключены. Передайте <code>--saves</code> для таблицы 4 классов U/M/L/P (численность, богатство, медиана, SoL, грамотность).</div>';
  }else{
    const si=saves.count-1, dt=period||saves.dates[si];
    let tbl=`<p class="lead">Четыре класса населения · <b>${escH(dt)}</b> (крестьяне <code>P</code> выделены отдельно; <code>wealth</code> — уровень богатства, не £).</p>`;
    tbl+='<div class="tw"><table><thead><tr><th>Класс</th><th class="n">Численность</th><th class="n">Доля</th><th class="n">Wealth ср.</th><th class="n">Wealth мед.</th><th class="n">SoL ср.</th><th class="n">Грамотность</th><th>Доступ к рынку (ADR-0346)</th></tr></thead><tbody>';
    const accessNote={
      U:'Прямой (s+e+b) + ранние фонды',
      M:'Огр. прямой (Joint Stock × грамот.) + массовые паи (Mutual Funds)',
      L:'Прямой 0% · Паи после Postal Savings + Mutual Funds',
      P:'0% до отмены Serfdom + Comm. Agri + Postal Savings'
    };
    ['U','M','L','P'].forEach(ck=>{
      function at(i){
        if(!isW)return (i===lo&&compare?sc.pop_first:sc?.pops)?.[ck]||{};
        const cd=saves.world.pops[ck];
        return {pop:cd.pop[i],sh:cd.share[i],wm:cd.w_mean[i],wmd:cd.w_med[i],sol:cd.sol[i],lit:cd.lit[i]};
      }
      const a=at(lo), b=at(hi);
      const pct=v=>fpct(v,1);
      const cells=[['pop',fm],['sh',pct],['wm',fx],['wmd',fx],['sol',fx],['lit',pct]]
        .map(([k,fmt])=>`<td class="n">${pair(a[k],b[k],fmt)}</td>`).join('');
      tbl+=`<tr><td><b>${escH(CLS_LABELS[ck])}</b></td>${cells}<td style="font-size:11.8px;color:var(--mut)">${accessNote[ck]}</td></tr>`;
    });
    tbl+='</tbody></table></div>';
    if(saves.count>=2){
      tbl+='<div class="grid2" style="margin-top:10px"><div><div id="ch_pops_sh_ts" class="chart"></div></div><div><div id="ch_pops_cls_ts" class="chart"></div></div></div>';
    }else{
      tbl+=`<div class="note" style="margin-top:8px">Передан 1 срез сейва (<b>${escH(dt)}</b>). Для временных графиков изменения долей численности и SoL 4 классов по годам передайте &ge; 2 сейвов.</div>`;
    }
    clsEl.innerHTML=tbl;
    if(saves.count>=2){
      const scSer=isW?null:getSaveCountrySeries();
      const shSer=isW
        ?['U','M','L','P'].map(k=>[CLS_LABELS[k],ptsFrom(saves.world.pops[k].share,100,saves.t)])
        :(scSer?['U','M','L','P'].map(k=>[CLS_LABELS[k],ptsFrom(scSer.pop_sh[k],100,saves.t)]):[]);
      drawChart('ch_pops_sh_ts',{title:`Доли численности 4 классов (U / M / L / P) по годам — ${lbl}, %`,unit:'%',yMin:0,yMax:100,series:shSer});
      const sSer=isW
        ?['U','M','L','P'].map(k=>[CLS_LABELS[k],ptsFrom(saves.world.pops[k].sol,1,saves.t)])
        :(scSer?['U','M','L','P'].map(k=>[CLS_LABELS[k],ptsFrom(scSer.pop_sol[k],1,saves.t)]):[]);
      drawChart('ch_pops_cls_ts',{title:`Динамика уровня жизни (SoL) по 4 классам — ${lbl}`,unit:'SoL',freeY:true,series:sSer});
    }
  }

  // 4-class assets comparison block (U / M / L / P as separate economic agents)
  const cmpEl=document.getElementById('popsAssetCompareBox');
  if(cmpEl){
    const depVal=Math.max(0,dep||0);
    const cashBase=(m0!=null)?Math.max(0,m0):Math.max(0,(sav||0)-depVal);
    const cashMetalVal=cashBase+Math.max(0,popm||0);
    // Exclude currency, debt and fund units from direct equity.
    const equitySeries=isW?[S['x.cap_s_g'],S['x.cap_e_g']]:[DATA.X[CUR]?.cap_s_g,DATA.X[CUR]?.cap_e_g];
    const eqVal=equitySeries.reduce((v,a)=>v+Math.max(0,lastVal(a||[])||0),0);
    // Investment fund shares held by pops
    let fundVal=0;
    if(saves){
      const si=saves.count-1;
      if(isW){
        const pu=(saves.world.funds.pop_units&&saves.world.funds.pop_units[si])||0;
        const bu=(saves.world.funds.bank_units&&saves.world.funds.bank_units[si])||0;
        const feq=(saves.world.funds.equity&&saves.world.funds.equity[si])||lastVal(S['fd.equity'])||0;
        const psh=(pu+bu>0)?(pu/(pu+bu)):0.5;
        fundVal=saves.world.funds.pop_value?.[si]??Math.max(0,feq>0?feq*psh:pu);
      }else if(sc&&sc.funds&&sc.funds.length){
        sc.funds.forEach(f=>{
          const pu=f.pu||0, bu=f.bu||0, feq=f.eq||0;
          const psh=(pu+bu>0)?(pu/(pu+bu)):0.5;
          fundVal+=Math.max(0,feq*psh);
        });
      }else{
        const fl=(DATA.fd_last&&DATA.fd_last[CUR])||{};
        fundVal=Math.max(0,(fl.equity||0)*0.5);
      }
    }else{
      if(isW){
        fundVal=Math.max(0,(lastVal(S['fd.equity'])||0)*0.5);
      }else{
        const fl=(DATA.fd_last&&DATA.fd_last[CUR])||{};
        fundVal=Math.max(0,(fl.equity||0)*0.5);
      }
    }

    const clsKeys=['U','M','L','P'];
    const clsCols={U:'--s1',M:'--s2',L:'--s3',P:'--s4'};
    const hasSavePops=Boolean(saves&&(isW||(sc&&sc.pops)));
    const popByCls={}, wMass={}, litByCls={};
    let totPopCls=0, totWMass=0;
    if(hasSavePops){
      const si=saves.count-1;
      clsKeys.forEach(ck=>{
        const cd=isW?saves.world.pops[ck]:((sc&&sc.pops&&sc.pops[ck])||{});
        const p=isW?(cd.pop[si]||0):(cd.pop||0);
        const wm=isW?(cd.w_mean[si]||0):(cd.wm||0);
        const lt=isW?(cd.lit[si]||0):(cd.lit||0);
        popByCls[ck]=p;
        wMass[ck]=p*Math.max(1,wm);
        litByCls[ck]=lt;
        totPopCls+=p;
        totWMass+=wMass[ck];
      });
    }
    const normWeights=(raw)=>{
      const s=clsKeys.reduce((a,k)=>a+(raw[k]||0),0);
      const out={};
      clsKeys.forEach(k=>{out[k]=s>0?(raw[k]||0)/s:0.25;});
      return out;
    };
    let wDep,wCash,wEq,wFund;
    if(hasSavePops&&totWMass>0){
      const mLit=Math.max(0.15,Math.min(1,litByCls.M||0.4));
      wDep=normWeights({U:wMass.U*0.75,M:wMass.M*1.00,L:wMass.L*0.25,P:wMass.P*0.05});
      wCash=normWeights({U:wMass.U*0.50,M:wMass.M*1.00,L:wMass.L*1.00,P:wMass.P*0.85});
      wEq=normWeights({U:wMass.U*1.00,M:wMass.M*0.35*mLit,L:0,P:0});
      wFund=normWeights({U:wMass.U*1.00,M:wMass.M*0.50,L:wMass.L*0.05,P:0});
    }else{
      wDep={U:0.35,M:0.50,L:0.12,P:0.03};
      wCash={U:0.15,M:0.35,L:0.30,P:0.20};
      wEq={U:0.85,M:0.15,L:0,P:0};
      wFund={U:0.65,M:0.32,L:0.03,P:0};
    }

    function fundAccess(weights,i,mutual){
      if(!saves)return weights;
      const early=saves.world.techs?.mutual_funds?.[i]===0||mutual===0?1:
        (isW?saves.world.funds.early_share?.[i]||0:0);
      return Object.fromEntries(clsKeys.map(k=>[k,weights[k]*(1-early)+(k==='U'?early:0)]));
    }
    if(saves)wFund=fundAccess(wFund,saves.count-1,sc?.laws?.techs?.includes('mutual_funds')===false?0:null);
    const rows=clsKeys.map(ck=>{
      const d=depVal*wDep[ck], c=cashMetalVal*wCash[ck], q=eqVal*wEq[ck], f=fundVal*wFund[ck];
      const tot=d+c+q+f;
      return {ck,dep:d,cash:c,eq:q,fund:f,tot,pop:popByCls[ck]||0,wSh:totWMass>0?(wMass[ck]/totWMass):null};
    });
    const grandTot=rows.reduce((a,r)=>a+r.tot,0);
    const maxClsTot=Math.max(...rows.map(r=>r.tot),1e-9);
    const avgPerCap=(hasSavePops&&totPopCls>0&&grandTot>0)?(grandTot/totPopCls):null;

    if(grandTot<=0){
      cmpEl.innerHTML='<div class="empty">Нет данных по финансовым активам для сравнения 4 классов.</div>';
    }else{
      const scopeTag=isW?'мировых':'страновых';
      let h=`<p class="lead">Совокупные оцениваемые активы населения (${escH(lbl)}): <b>${fm(grandTot)}</b> (вклады ${fm(depVal)}, нал.+металл ${fm(cashMetalVal)}, прямые акции ${fm(eqVal)}, паи фондов ${fm(fundVal)}).${hasSavePops?' Веса классов откалиброваны по <code>pop × wealth</code> из сейва и правилам доступа ADR-0342/0346.':' <span class="badge b-warn">Без сейва</span> применены базовые модельные веса XIX в.'}</p>`;

      // 1) Share bars: assets share vs population share
      h+='<div style="display:grid;grid-template-columns:1fr;gap:4px;margin:8px 0 12px">';
      h+=`<div style="font-size:11.5px;color:var(--mut)"><b>Доля в ${scopeTag} активах населения (%)</b></div><div class="sbar">`;
      rows.forEach(r=>{
        const pct=100*r.tot/grandTot;
        if(pct>0.2)h+=`<span style="width:${pct.toFixed(2)}%;background:var(${clsCols[r.ck]})" title="${escH(CLS_LABELS[r.ck])}: ${pct.toFixed(1)}% (${fm(r.tot)})"></span>`;
      });
      h+='</div>';
      if(hasSavePops&&totPopCls>0){
        h+='<div style="font-size:11.5px;color:var(--mut)"><b>Для сравнения — доля в численности населения (%)</b></div><div class="sbar">';
        rows.forEach(r=>{
          const pct=100*r.pop/totPopCls;
          if(pct>0.2)h+=`<span style="width:${pct.toFixed(2)}%;background:var(${clsCols[r.ck]})" title="${escH(CLS_LABELS[r.ck])}: ${pct.toFixed(1)}% населения (${fm(r.pop)})"></span>`;
        });
        h+='</div>';
      }
      h+='<div class="leg" style="margin-top:2px">'+clsKeys.map(ck=>{
        const r=rows.find(x=>x.ck===ck);
        return `<span><i style="background:var(${clsCols[ck]})"></i>${escH(CLS_LABELS[ck])}: <b>${fpct(r.tot/grandTot,1)}</b>${hasSavePops&&totPopCls>0?` (нас. ${fpct(r.pop/totPopCls,1)})`:''}</span>`;
      }).join('')+'</div></div>';

      // 2) Horizontal stacked bar chart by class (absolute values + asset composition)
      const aCols=[['dep','Вклады','--s1'],['cash','Наличные + металл','--s2'],['eq','Прямой рынок акций','--s3'],['fund','Паи фондов','--s4']];
      h+='<div style="margin:10px 0 12px"><div style="font-size:12px;font-weight:700;margin-bottom:6px">Абсолютные активы 4 классов и структура портфеля</div>';
      rows.forEach(r=>{
        const barW=100*r.tot/maxClsTot;
        const segs=aCols.map(([k,nm,col])=>{
          const w=r.tot>0?(100*r[k]/r.tot):0;
          return w>0?`<span style="min-width:3px;width:${w}%;background:var(${col})" title="${nm}: ${fm(r[k])} (${w.toFixed(1)}% портфеля ${r.ck})"></span>`:'';
        }).join('');
        h+=`<div style="display:grid;grid-template-columns:138px 1fr 142px;align-items:center;gap:8px;margin:5px 0">
          <div style="font-size:12px;font-weight:600">${escH(CLS_LABELS[r.ck])}</div>
          <div style="display:flex;height:18px;width:${barW}%">${segs}</div>
          <div style="font:600 11.8px var(--mono);text-align:right">${fm(r.tot)} <span style="color:var(--mut)">(${fpct(r.tot/grandTot,1)})</span></div>
        </div>`;
      });
      h+='<div class="leg" style="margin-top:4px">'+aCols.map(([,nm,col])=>`<span><i style="background:var(${col})"></i>${nm}</span>`).join('')+'</div></div>';

      // 3) Comparison table: per-capita vs share of total assets
      h+=`<div class="tw"><table><thead><tr><th>Класс</th>${hasSavePops?'<th class="n">Население (%)</th>':''}<th class="n">Вклады</th><th class="n">Нал. + металл</th><th class="n">Акции</th><th class="n">Паи фондов</th><th class="n">Всего активов</th><th class="n">Доля в ${scopeTag} активах</th>${hasSavePops?'<th class="n">На душу (£/чел.)</th><th class="n">К среднему</th><th class="n">Доля Wealth×Pop</th>':''}</tr></thead><tbody>`;
      rows.forEach(r=>{
        const pc=(hasSavePops&&r.pop>0)?(r.tot/r.pop):null;
        const mult=(pc!=null&&avgPerCap&&avgPerCap>0)?(pc/avgPerCap):null;
        h+=`<tr><td><b>${escH(CLS_LABELS[r.ck])}</b></td>`
          +(hasSavePops?`<td class="n">${fm(r.pop)} <span style="color:var(--mut)">(${totPopCls?fpct(r.pop/totPopCls,1):'—'})</span></td>`:'')
          +`<td class="n">${fm(r.dep)}</td><td class="n">${fm(r.cash)}</td><td class="n">${fm(r.eq)}</td><td class="n">${fm(r.fund)}</td>`
          +`<td class="n"><b>${fm(r.tot)}</b></td><td class="n"><b>${fpct(r.tot/grandTot,1)}</b></td>`
          +(hasSavePops?`<td class="n">${pc!=null?fx(pc):'—'}</td><td class="n">${mult!=null?'×'+fx(mult):'—'}</td><td class="n">${r.wSh!=null?fpct(r.wSh,1):'—'}</td>`:'')
          +'</tr>';
      });
      h+=`<tr><td><b>Итого</b></td>`
        +(hasSavePops?`<td class="n"><b>${fm(totPopCls)}</b> (100%)</td>`:'')
        +`<td class="n"><b>${fm(depVal)}</b></td><td class="n"><b>${fm(cashMetalVal)}</b></td><td class="n"><b>${fm(eqVal)}</b></td><td class="n"><b>${fm(fundVal)}</b></td>`
        +`<td class="n"><b>${fm(grandTot)}</b></td><td class="n"><b>100%</b></td>`
        +(hasSavePops?`<td class="n"><b>${avgPerCap!=null?fx(avgPerCap):'—'}</b></td><td class="n">×1,00</td><td class="n">100%</td>`:'')
        +'</tr></tbody></table></div>';
      const scSerA=isW?null:getSaveCountrySeries();
      const canAssetTs=Boolean(saves&&saves.count>=2&&(isW||scSerA));
      if(canAssetTs){
        h+='<div id="ch_pops_asset_sh_ts" class="chart" style="margin-top:12px"></div>';
      }else if(saves&&saves.count===1){
        h+=`<div class="note" style="margin-top:8px">Передан 1 срез сейва — для временного графика динамики долей активов 4 классов по годам передайте &ge; 2 сейвов.</div>`;
      }
      cmpEl.innerHTML=h;
      if(canAssetTs){
        const valAtT=(arr,tVal)=>{
          if(!arr||!arr.length||!DATA.t||!DATA.t.length)return null;
          let bi=0, bd=Infinity;
          for(let i=0;i<DATA.t.length;i++){
            const d=Math.abs(DATA.t[i]-tVal);
            if(d<bd){bd=d;bi=i;}
          }
          for(let j=bi;j>=0;j--){if(arr[j]!=null)return arr[j];}
          for(let j=bi+1;j<arr.length;j++){if(arr[j]!=null)return arr[j];}
          return null;
        };
        const assetShTs={U:[],M:[],L:[],P:[]};
        for(let idx=0;idx<saves.count;idx++){
          const tv=saves.t[idx];
          const savT=isW?valAtT(S['a.savings'],tv):valAtT(cc.savings,tv);
          const depT=Math.max(0,(isW?valAtT(S['a.deposits'],tv):valAtT(cc.deposits,tv))||0);
          const popmT=Math.max(0,(isW?valAtT(S['a.popm'],tv):valAtT(cc.popm,tv))||0);
          const m0T=isW?valAtT(S['w.m0'],tv):valAtT(cc.m0||cc.m0_est,tv);
          const cashT=((m0T!=null)?Math.max(0,m0T):Math.max(0,(savT||0)-depT))+popmT;
          const eqT=equitySeries.reduce((v,a)=>v+Math.max(0,valAtT(a||[],tv)||0),0);
          let fundT=0;
          if(isW){
            const pu=(saves.world.funds.pop_units&&saves.world.funds.pop_units[idx])||0;
            const bu=(saves.world.funds.bank_units&&saves.world.funds.bank_units[idx])||0;
            const feq=(saves.world.funds.equity&&saves.world.funds.equity[idx])||valAtT(S['fd.equity'],tv)||0;
            const psh=(pu+bu>0)?(pu/(pu+bu)):0.5;
            fundT=saves.world.funds.pop_value?.[idx]??Math.max(0,feq>0?feq*psh:pu);
          }else{
            const fdeq=valAtT((cc._fd||{}).equity,tv)||0;
            fundT=scSerA?.fund_value?.[idx]??Math.max(0,fdeq*0.5);
          }
          const wmT={}, ltT={};
          let totWMT=0;
          clsKeys.forEach(ck=>{
            const pWeight=isW?(saves.world.pops[ck].pop[idx]||0):(scSerA.pop_sh[ck][idx]||0);
            const wmV=isW?(saves.world.pops[ck].w_mean[idx]||0):(scSerA.pop_wm[ck][idx]||0);
            const ltV=isW?(saves.world.pops[ck].lit[idx]||0):((scSerA.pop_lit&&scSerA.pop_lit[ck]&&scSerA.pop_lit[ck][idx])||0);
            wmT[ck]=pWeight*Math.max(1,wmV);
            ltT[ck]=ltV;
            totWMT+=wmT[ck];
          });
          if(totWMT<=0||(depT+cashT+eqT+fundT)<=0){
            clsKeys.forEach(ck=>assetShTs[ck].push(null));
            continue;
          }
          const mLitT=Math.max(0.15,Math.min(1,ltT.M||0.4));
          const wD=normWeights({U:wmT.U*0.75,M:wmT.M*1.00,L:wmT.L*0.25,P:wmT.P*0.05});
          const wC=normWeights({U:wmT.U*0.50,M:wmT.M*1.00,L:wmT.L*1.00,P:wmT.P*0.85});
          const wE=normWeights({U:wmT.U*1.00,M:wmT.M*0.35*mLitT,L:0,P:0});
          const wF=fundAccess(normWeights({U:wmT.U*1.00,M:wmT.M*0.50,L:wmT.L*0.05,P:0}),idx,scSerA?.mutual?.[idx]);
          const cTots={};
          let gT=0;
          clsKeys.forEach(ck=>{
            cTots[ck]=depT*wD[ck]+cashT*wC[ck]+eqT*wE[ck]+fundT*wF[ck];
            gT+=cTots[ck];
          });
          clsKeys.forEach(ck=>{assetShTs[ck].push(gT>0?(100*cTots[ck]/gT):null);});
        }
        drawChart('ch_pops_asset_sh_ts',{
          title:`Динамика долей активов 4 классов (U / M / L / P) по годам — ${lbl}, %`,unit:'%',yMin:0,yMax:100,
          series:clsKeys.map(ck=>[CLS_LABELS[ck],ptsFrom(assetShTs[ck],1,saves.t)])
        });
      }
    }
  }

  // Savings / Deposits / Hoard / M0 chart
  if(isW){
    drawChart('ch_pops_sav',{title:'Сбережения, вклады, кубышка (металл) и M0 мира, млн',unit:'млн',series:[
      ['Сбережения',ptsFrom(S['a.savings'],M)],['Вклады',ptsFrom(S['a.deposits'],M)],
      ['Кубышка (металл)',ptsFrom(S['a.popm'],M)],['Наличные (M0)',ptsFrom(S['w.m0'],M)]
    ]});
  }else{
    drawChart('ch_pops_sav',{title:`Сбережения, вклады, кубышка и M0 — ${CUR}, млн`,unit:'млн',series:[
      ['Сбережения',ptsFrom(cc.savings,M)],['Вклады',ptsFrom(cc.deposits,M)],
      ['Кубышка (металл)',ptsFrom(cc.popm,M)],['Наличные (M0)',ptsFrom(cc.m0||cc.m0_est,M)]
    ]});
  }
  drawChart('ch_pops_hl',{title:`Потери держателей по 4 классам (EFJ|hold_loss) — ${lbl}`,unit:'ур. wealth',series:[
    ['Высший (U)',ptsFrom(hlU,1)],['Средний (M)',ptsFrom(hlM,1)],
    ['Нижний (L)',ptsFrom(hlL,1)],['Крестьяне (P)',ptsFrom(hlP,1)]
  ]});
}

// =========================================================================
// TAB 4: БИРЖИ И ФОНДЫ
// =========================================================================
function renderMarkets(){
  const lbl=getScopeLabel(), S=DATA.S, M=1e-6, isW=(CUR==='WORLD');
  const cc=isW?{}:(DATA.C[CUR]||{});
  document.getElementById('mktTitle').textContent='4. Биржи (1-й/2-й эшелон, облигации, FX) и инвестиционные фонды — '+lbl;

  // World or selected exchange turnover breakdown: securities vs FX separated into honest scales
  const x=DATA.X[CUR_XCH]||{};
  drawChart('ch_xch_to',{title:`Фондовый оборот биржи ${CUR_XCH||'—'} (акции, облигации, паи), тыс. зол.`,unit:'тыс. зол.',series:[
    ['1-й эшелон — компании (to_s_g)',ptsFrom(x.to_s_g,1e-3)],
    ['2-й эшелон — сектора (to_e_g)',ptsFrom(x.to_e_g,1e-3)],
    ['Облигации (to_b_g)',ptsFrom(x.to_b_g,1e-3)],
    ['Паи фондов (to_f_g)',ptsFrom(x.to_f_g,1e-3)]
  ]});
  drawChart('ch_xch_fx',{title:`Валютный оборот FX биржи ${CUR_XCH||'—'} (to_fx_g), тыс. зол.`,unit:'тыс. зол.',series:[
    ['Валюта FX (to_fx_g)',ptsFrom(x.to_fx_g,1e-3)],
    ['Всего оборот биржи (to_g)',ptsFrom(x.to_g,1e-3)]
  ]});
  drawChart('ch_xch_liq',{title:`Ликвидность стакана (bid/ask), капитализация и NAV/heat — ${CUR_XCH||'—'}`,unit:'тыс. зол.',series:[
    ['Заявки покупки (bid_vol)',ptsFrom(x.bid_vol,1e-3)],['Заявки продажи (ask_vol)',ptsFrom(x.ask_vol,1e-3)],
    ['Капитализация (cap_g)',ptsFrom(x.cap_g,1e-3)]
  ]});
  drawChart('ch_xch_heat',{title:`Перегрев (heat) и NAV — ${CUR_XCH||'—'}`,unit:'×',series:[
    ['Перегрев (heat)',ptsFrom(x.heat,1)],['NAV',ptsFrom(x.nav,1)]
  ]});

  // Funds chart (assets, equity, debt) + separate real-scale arbitrage chart (no x100)
  if(isW){
    drawChart('ch_mkt_funds',{title:'Инвестиционные фонды мира (EFU): активы, капитал и плечо (debt), млн',unit:'млн',series:[
      ['Активы (assets)',ptsFrom(S['fd.assets'],M)],['Капитал (equity)',ptsFrom(S['fd.equity'],M)],
      ['Долг / плечо (debt)',ptsFrom(S['fd.debt'],M)]
    ]});
    drawChart('ch_mkt_arb',{title:'Межбиржевой арбитраж фондов мира (fd.arb), тыс. зол. (реальный масштаб)',unit:'тыс. зол.',series:[
      ['Оборот спред-фонда (fd.arb)',ptsFrom(S['fd.arb'],1e-3)],
      [`Арбитраж на бирже ${CUR_XCH||'—'} (fund_arb)`,ptsFrom(x.fund_arb,1e-3)]
    ]});
  }else{
    const fd=cc._fd||{};
    drawChart('ch_mkt_funds',{title:`Инвестиционные фонды — ${CUR}, тыс.`,unit:'тыс.',series:[
      ['Активы',ptsFrom(fd.assets,1e-3)],['Капитал (equity)',ptsFrom(fd.equity,1e-3)],
      ['Долг / плечо',ptsFrom(fd.debt,1e-3)],['PnL',ptsFrom(fd.pnl,1e-3)]
    ]});
    drawChart('ch_mkt_arb',{title:`Оборот спред-фонда (fd.arb) — ${CUR}, тыс. зол. (реальный масштаб)`,unit:'тыс. зол.',series:[
      ['Оборот спред-фонда (fd.arb)',ptsFrom(fd.arb,1e-3)]
    ]});
  }

  // Funds table (EFU + save containers if available) & Companies table
  const box=document.getElementById('mktTablesBox');
  let html='';
  const fds=Object.entries(DATA.fd_last||{}).filter(([c])=>isW||c===CUR);
  if(fds.length){
    html+='<h3>Инвестиционные фонды (EFU|dep, последний срез)</h3><div class="tw"><table><thead><tr><th>Страна</th><th class="n">Активы</th><th class="n">Капитал (equity)</th><th class="n">Долг</th><th class="n">Плечо (D/E)</th><th class="n">Паи (units)</th><th class="n">PnL</th><th class="n">Арбитраж (зол.)</th></tr></thead><tbody>';
    fds.sort((a,b)=>(b[1].assets||0)-(a[1].assets||0)).forEach(([c,f],i)=>{
      const eq=f.equity!=null?f.equity:f.capital;
      const d2e=(eq&&eq>0&&f.debt!=null)?(f.debt/eq):null;
      html+=`<tr${i>=15?' class="xrow" hidden':''}><td>${escH(c)}</td><td class="n">${fm(f.assets)}</td><td class="n">${fm(eq)}</td><td class="n">${fm(f.debt)}</td><td class="n">${d2e!=null?fx(d2e)+'×':'—'}</td><td class="n">${fm(f.units!=null?f.units:f.shares)}</td><td class="n">${fm(f.pnl)}</td><td class="n">${fx(f.arb)}</td></tr>`;
    });
    html+='</tbody></table></div>'+(fds.length>15?`<button type="button" class="more-btn" data-tot="${fds.length}">Показать все (${fds.length})</button>`:'');
  }
  // Save fund containers for selected country
  const sc=isW?null:getSaveCountry();
  if(sc&&sc.funds&&sc.funds.length){
    html+=`<h3 style="margin-top:14px">Слоты фондов в сейве (${escH(CUR)})</h3><div class="tw"><table><thead><tr><th>Стиль</th><th class="n">NAV</th><th class="n">Капитал</th><th class="n">Долг</th><th class="n">Касса</th><th class="n">Паи банков / нас.</th><th class="n">Портфель (b / m / e1..e4)</th></tr></thead><tbody>`;
    sc.funds.forEach(f=>{
      const pf=['b','m','e1','e2','e3','e4'].map(k=>f['rq_'+k]!=null?`${k}:${fm(f['rq_'+k])}`:'').filter(Boolean).join(' · ')||'—';
      html+=`<tr><td><code>${escH(f.st||'fund')}</code>${f.str?' <span class="badge b-bad">stress</span>':''}</td><td class="n">${fx(f.nav)}</td><td class="n">${fm(f.eq)}</td><td class="n">${fm(f.dbt)}</td><td class="n">${fm(f.csh)}</td><td class="n">${fm(f.bu)} / ${fm(f.pu)}</td><td class="n" style="font-size:11px">${escH(pf)}</td></tr>`;
    });
    html+='</tbody></table></div>';
  }
  // Top companies
  const cos=isW
    ?Object.entries(DATA.co_top||{}).flatMap(([cn,arr])=>arr.map(x=>Object.assign({_cty:cn},x))).sort((a,b)=>(b.acc||0)-(a.acc||0)).slice(0,40)
    :((DATA.co_top||{})[CUR]||[]);
  if(cos.length){
    html+=`<h3 style="margin-top:14px">Крупнейшие компании — 1-й эшелон (EFJ|comp)</h3><div class="tw"><table><thead><tr>${isW?'<th>Страна</th>':''}<th>Компания</th><th class="n">Уровни</th><th class="n">Счёт (acc)</th><th class="n">Касса</th><th class="n">Долг</th><th class="n">Дивиденды</th><th class="n">Дистресс</th></tr></thead><tbody>`;
    cos.forEach((c,i)=>{
      html+=`<tr${i>=15?' class="xrow" hidden':''}>${isW?`<td>${escH(c._cty)}</td>`:''}<td>${escH(c.name)}</td><td class="n">${fx(c.levels)}</td><td class="n">${fm(c.acc)}</td><td class="n">${fm(c.cash)}</td><td class="n">${fm(c.debt)}</td><td class="n">${fm(c.div)}</td><td class="n">${c.distress>0?'<span class="badge b-bad">'+fx(c.distress)+'</span>':'0'}</td></tr>`;
    });
    html+='</tbody></table></div>'+(cos.length>15?`<button type="button" class="more-btn" data-tot="${cos.length}">Показать все (${cos.length})</button>`:'');
  }
  box.innerHTML=html||'<div class="empty">Нет данных по фондам и компаниям для выбранного субъекта.</div>';
  wireExpandables(box);
}

// =========================================================================
// TAB 5: ДЕНЬГИ И ЦЕНЫ
// =========================================================================
function renderMoney(){
  const lbl=getScopeLabel(), S=DATA.S, M=1e-6, isW=(CUR==='WORLD');
  const cc=isW?{}:(DATA.C[CUR]||{}), e=isW?{}:(DATA.end[CUR]||{});
  document.getElementById('moneyTitle').textContent='5. Деньги (M0–M3), скорость V, Закон обратного притока, CPI и потоки EFF| — '+lbl;

  if(isW){
    const m0=lastVal(S['w.m0']), m1=lastVal(S['w.m1']), m2=lastVal(S['w.m2'])||lastVal(S['a.m2']), m3=lastVal(S['w.m3']);
    const gdp=lastVal(S['a.gdp'])||lastVal(S['w.gdp']);
    const vel=(gdp&&m2)?(gdp/m2):null;
    const inf=lastVal(S['a.infl_w']), real=lastVal(S['a.real_w']);
    document.getElementById('moneyKpis').innerHTML=kpiHtml([
      ['M0 / M1',fm(m0)+' / '+fm(m1),m2?fpct((m0||0)/m2)+' M2':''],
      ['M2 / M3',fm(m2)+' / '+fm(m3),m2&&m3?`M3/M2 = ×${(m3/m2).toFixed(2)}`:''],
      ['Скорость V = GDP/M2',fx(vel),gdp&&m2?`M2/GDP = ${fpct(m2/gdp)}`:''],
      ['Инфляция CPI (г/г)',fpct(inf,2),'взв. по ВВП'],
      ['Реальная ставка (a.real_w)',fpct(real,2),'lrate_w − infl_w'],
    ]);
    drawChart('ch_m_agg',{title:'Денежная масса мира M0 / M1 / M2 / M3, млн',unit:'млн',series:[
      ['M0',ptsFrom(S['w.m0'],M)],['M1',ptsFrom(S['w.m1'],M)],['M2',ptsFrom(S['w.m2'],M)],['M3',ptsFrom(S['w.m3'],M)]
    ]});
    drawChart('ch_m_cpi',{title:'Инфляция CPI, реальная кредитная ставка (a.real_w) и скорость V',unit:'% / ×',freeY:true,series:[
      ['Годовая инфляция CPI (%)',ptsFrom(S['a.infl_w'],100)],
      ['Реальная ставка a.real_w (%)',ptsFrom(S['a.real_w'],100)],
      ['Скорость V = GDP/M2',ptsFrom(S['a.vel_w'],1)]
    ]});
    drawChart('ch_m_reflux',{title:'Закон обратного притока: обязательства (liab_conv) vs резерв (res_conv) и кубышка, млн',unit:'млн',series:[
      ['Погаш. обяз. (liab_conv)',ptsFrom(S['a.liab_conv'],M)],
      ['Доступный резерв (res_conv)',ptsFrom(S['a.res_conv'],M)],
      ['Кубышка нас. (popm)',ptsFrom(S['a.popm'],M)],
      ['Цель кубышки',ptsFrom(S['a.target_money'],M)]
    ]});
  }else{
    const m0arr=cc.m0||cc.m0_est;
    const m0=lastVal(m0arr), m1=lastVal(cc.m1), m2=lastVal(cc.m2), m3=lastVal(cc.m3);
    const vel=(e.gdp&&m2)?(e.gdp/m2):null;
    const inf=lastVal(cc.infl), lr=lastVal(cc.lrate), real=(lr!=null&&inf!=null)?(lr-inf):null;
    document.getElementById('moneyKpis').innerHTML=kpiHtml([
      [cc.m0?'M0':'M0 (оц.)',fm(m0),m2&&m0!=null?fpct(m0/m2)+' M2':''],
      ['M1 / M2 / M3',`${fm(m1)} / ${fm(m2)} / ${fm(m3)}`,''],
      ['Скорость V = GDP/M2',fx(vel),e.gdp&&m2?`M2/GDP = ${fpct(m2/e.gdp)}`:''],
      ['Инфляция CPI',fpct(inf,2),'г/г'],
      ['Реальная ставка',fpct(real,2),'lrate − CPI'],
    ]);
    drawChart('ch_m_agg',{title:`M0 / M1 / M2 / M3 — ${CUR}, млн`,unit:'млн',series:[
      [cc.m0?'M0':'M0 (оц.)',ptsFrom(m0arr,M)],['M1',ptsFrom(cc.m1,M)],['M2',ptsFrom(cc.m2,M)],['M3',ptsFrom(cc.m3,M)]
    ]});
    const realPts=[];
    if(cc.lrate&&cc.infl){for(let i=0;i<T.length;i++)if(cc.lrate[i]!=null&&cc.infl[i]!=null)realPts.push([T[i],(cc.lrate[i]-cc.infl[i])*100]);}
    drawChart('ch_m_cpi',{title:`Инфляция CPI, реальная ставка и скорость V — ${CUR}`,unit:'% / ×',freeY:true,series:[
      ['Инфляция CPI (%)',ptsFrom(cc.infl,100)],['Реальная ставка (%)',realPts],['Скорость V',ratioPts(cc.gdp,cc.m2,1)]
    ]});
    drawChart('ch_m_reflux',{title:`Обратный приток и резерв: liab_conv vs res_conv и кубышка — ${CUR}, млн`,unit:'млн',series:[
      ['Погаш. обяз. (liab_conv)',ptsFrom(cc.liab_conv,M)],['Доступный резерв (res_conv)',ptsFrom(cc.res_conv,M)],
      ['Резерв ЦБ (cbm)',ptsFrom(cc.cbm,M)],['Кубышка нас. (popm)',ptsFrom(cc.popm,M)]
    ]});
  }

  // EFF gross flows
  const src=isW?DATA.eff_w:(DATA.eff_c[CUR]||{});
  document.querySelectorAll('#assetPills button').forEach(btn=>{
    const ak=btn.dataset.asset, cnt=Object.keys(src[ak]||{}).length;
    btn.textContent=`${ASSET_SHORT[ak]||ak} (${cnt})`;
    btn.style.opacity=cnt>0?'1':'0.55';
    btn.classList.toggle('active',ak===CUR_ASSET);
  });
  const amap=src[CUR_ASSET]||{}, dkeys=Object.keys(amap), assetLbl=ASSET_LABELS[CUR_ASSET]||CUR_ASSET;
  const isMetal=(CUR_ASSET==='gold'||CUR_ASSET==='silver');
  const effNote=document.getElementById('effNote');
  if(dkeys.length){
    const totVal=dkeys.reduce((acc,dk)=>acc+sumArr(amap[dk].v),0);
    effNote.innerHTML=`<span class="badge b-ok">EFF| валовые потоки</span> Актив <b>${escH(assetLbl)}</b> (${escH(lbl)}): направлений <b>${dkeys.length}</b>, суммарный оборот <b>${fm(totVal)}</b>.`;
    drawChart('ch_eff_flows',{title:`Валовые месячные потоки EFF|: ${assetLbl} (${lbl})`,unit:isMetal?'физ. ед.':'ден./паи',series:dkeys.map(dk=>[dk,ptsFrom(amap[dk].v,1)])});
  }else{
    effNote.innerHTML=DATA.has_eff?`<span class="badge b-info">EFF|</span> Нет ненулевых потоков по активу <b>${escH(assetLbl)}</b> для ${escH(lbl)}.`:`<span class="badge b-warn">Старый лог</span> Строки EFF| отсутствуют.`;
    drawChart('ch_eff_flows',{title:`Валовые потоки EFF|: ${assetLbl}`,unit:'',series:[]});
  }
  const tblEl=document.getElementById('effTableCard');
  if(tblEl){
    let html=`<h3>Сводка всех активов EFF| (${escH(lbl)}) — клик по строке переключает актив</h3><div class="tw"><table><thead><tr><th>Актив</th><th>Код</th><th class="n">Направлений</th><th class="n">Суммарный оборот</th><th class="n">Последний мес.</th></tr></thead><tbody>`;
    ASSET_ORDER.forEach(ak=>{
      const m=src[ak]||{}, ks=Object.keys(m);
      const tot=ks.reduce((s,dk)=>s+sumArr(m[dk].v),0), lv=ks.reduce((s,dk)=>s+(lastVal(m[dk].v)||0),0);
      const st=ak===CUR_ASSET?' style="background:var(--info-bg);font-weight:600;cursor:pointer"':' style="cursor:pointer"';
      html+=`<tr class="eff-row" data-asset="${escH(ak)}"${st}><td>${escH(ASSET_SHORT[ak]||ak)}</td><td><code>${escH(ak)}</code></td><td class="n">${ks.length}</td><td class="n">${ks.length?fm(tot):'—'}</td><td class="n">${ks.length?fm(lv):'—'}</td></tr>`;
    });
    html+='</tbody></table></div>';
    tblEl.innerHTML=html;
    tblEl.querySelectorAll('tr.eff-row').forEach(tr=>tr.addEventListener('click',()=>{CUR_ASSET=tr.dataset.asset;renderMoney();}));
  }

  // Physical gold & silver
  drawChart('ch_phys_gold',{title:'Мировой физический баланс золота, тов/нед',unit:'тов/нед',series:[
    ['Добыто',ptsFrom(S['m.prod_g'],1)],['Приход на счета',ptsFrom(S['m.buyw_g'],1)],
    ['Заказы рынков',ptsFrom(S['m.buyo_g'],1)],['Уход со счетов',ptsFrom(S['m.sellw_g'],1)]
  ]});
  drawChart('ch_phys_silver',{title:'Мировой физический баланс серебра, тов/нед',unit:'тов/нед',series:[
    ['Добыто',ptsFrom(S['m.prod_s'],1)],['Приход на счета',ptsFrom(S['m.buyw_s'],1)],
    ['Заказы рынков',ptsFrom(S['m.buyo_s'],1)],['Уход со счетов',ptsFrom(S['m.sellw_s'],1)]
  ]});
}

// =========================================================================
// TAB 6: БАНКИ И ГОСУДАРСТВО
// =========================================================================
function renderBanks(){
  const lbl=getScopeLabel(), S=DATA.S, M=1e-6, isW=(CUR==='WORLD');
  const cc=isW?{}:(DATA.C[CUR]||{}), e=isW?{}:(DATA.end[CUR]||{});
  document.getElementById('banksTitle').textContent='6. Банки (L/D, капитал, ставки) и государство (долг, бюджет, кубышка) — '+lbl;
  const ev=DATA.cycle?.[CUR], b=DATA.bank_end?.[CUR];
  const cards=DATA.cycle?[
    ['Набеги ≈',ev?.bank_run||0,lbl],['Банкротства банков',ev?.bank_fail||0,lbl],
    ['Эпизоды дефолта',ev?.default||0,lbl],['Банкротства стран',ev?.bankruptcy_declared||0,lbl],['Сжатия без паники',ev?.crunch_solo||0,lbl],['Сжатия с паникой',ev?.crunch_panic||0,lbl],
    ['Потери ЦБ',fm(ev?.cb_loss||0),lbl]]:[];
  if(b)cards.push(['Металл',fm(b.bankm),'bankm'],
    ['Металл / вклады',fpct(b.dep?b.bankm/b.dep:null),'bankm / dep'],
    ['Госдолг / ВВП',fpct(b.gdp?b.debt/b.gdp:null),lbl],
    ['Иностранные облигации / долг',fpct(b.debt?b.bonds_abroad/b.debt:null),lbl],
    ['ВВП в золоте',fm(b.gdp_gold),'ВВП × gpm']);
  document.getElementById('cycleKpis').innerHTML=kpiHtml(cards);
  const metricPills=document.getElementById('ratesMetricPills');
  const ibCountries=DATA.countries.filter(c=>DATA.C[c]&&DATA.C[c].ib_rate&&DATA.C[c].ib_rate.some(v=>v!=null&&v>0));

  function accountKpis(series){
    return [
      ['cap_active','Капитал действующих банков','включая местные книги'],
      ['cap_sleep','Капитал спящих банков','без ликвидации'],
      ['cap_liq','Капитал при ликвидации','включая спящие книги в ликвидации'],
      ['cap_residual','Остаток капитала','счёт страны минус книги'],
      ['pop_month','Из вкладов в бюджет POP','за месяц'],
      ['pop_week','Из вкладов в бюджет POP','последняя неделя']
    ].filter(([k])=>series(k)).map(([k,label,note])=>[label,fm(lastVal(series(k))),note]);
  }
  if(isW){
    if(metricPills)metricPills.hidden=false;
    const dep=lastVal(S['w.deposits']||S['a.deposits']), ln=lastVal(S['w.loans']||S['a.loans']);
    const cap=lastVal(S['w.bkcap']||S['a.bkcap']), cbd=lastVal(S['w.cbdebt']);
    const debt=lastVal(S['a.debt']), tr=lastVal(S['w.treasury']||S['a.treasury']), trm=lastVal(S['a.trm']);
    const wLr=lastVal(S['a.lrate_w']), wDr=lastVal(S['a.drate_w']);
    document.getElementById('banksKpis').innerHTML=kpiHtml([
      ['L/D мира (кредиты/вклады)',dep?fpct((ln||0)/dep):'—',`${fm(ln)} / ${fm(dep)}`],
      ['Капитал банков / вклады',dep?fpct((cap||0)/dep):'—',`капитал ${fm(cap)}`],
      ...accountKpis(k=>S['a.'+k]),
      ['Долг банков ЦБ (cbdebt)',fm(cbd),'рефинансирование'],
      ['Кредит / Депозит / Спред',`${fpct(wLr,2)} / ${fpct(wDr,2)}`,wLr!=null&&wDr!=null?`спред ${fpct(wLr-wDr,2)}`:''],
      ['Госдолг / Казна',`${fm(debt)} / ${fm(tr)}`,'мир'],
      ['Кубышка казны (trm)',fm(trm),'физ. металл казны'],
    ]);
    drawChart('ch_bk_bal',{title:'Банки мира: вклады, кредиты, капитал и долг ЦБ, млн',unit:'млн',series:[
      ['Вклады',ptsFrom(S['w.deposits']||S['a.deposits'],M)],['Кредиты',ptsFrom(S['w.loans']||S['a.loans'],M)],
      ['Капитал банков',ptsFrom(S['w.bkcap']||S['a.bkcap'],M)],['Долг ЦБ (cbdebt)',ptsFrom(S['w.cbdebt'],M)]
    ]});
    drawChart('ch_bk_ratios',{title:'Банковские коэффициенты мира: L/D и Капитал/Вклады, %',unit:'%',series:[
      ['EFJ (BC + CC) / dep',ptsFrom(DATA.indices.ld_total_pct)],
      ['EFJ BC / dep',ptsFrom(DATA.indices.ld_bc_pct)],
      ['EFW L/D (Кредиты / Вклады, %)',ratioPts(S['w.loans']||S['a.loans'],S['w.deposits']||S['a.deposits'],100)],
      ['Капитал / Вклады (bkcap/dep, %)',ratioPts(S['w.bkcap']||S['a.bkcap'],S['w.deposits']||S['a.deposits'],100)]
    ]});
    const mCfg={
      base_rate:{title:'Ключевая ставка ЦБ (base_rate) — топ-6 держав, % год.',list:DATA.big.slice(0,6),key:'base_rate'},
      grate:{title:'Суверенная доходность (grate) — топ-6 держав, % год.',list:DATA.big.slice(0,6),key:'grate'},
      ib_rate:{title:`Межбанк без ЦБ (ib_rate, ${ibCountries.length} стран) — топ-6, % год.`,list:ibCountries.slice(0,6),key:'ib_rate'}
    }[CUR_RATE_METRIC]||{title:'Ключевая ставка ЦБ, %',list:DATA.big.slice(0,6),key:'base_rate'};
    drawChart('ch_bk_rates_nom',{title:mCfg.title,unit:'% год.',series:mCfg.list.map(c=>[c,ptsFrom((DATA.C[c]||{})[mCfg.key],100)])});
    drawChart('ch_bk_rates_sp',{title:'Банковские ставки мира (lrate vs dep_rate) и спред, % год.',unit:'% год.',series:[
      ['Кредитная (lrate)',ptsFrom(S['a.lrate_w'],100)],['Депозитная (dep_rate)',ptsFrom(S['a.drate_w'],100)],
      ['Спред',diffPts(S['a.lrate_w'],S['a.drate_w'],100)]
    ]});
    drawChart('ch_bk_state',{title:'Государство мира: госдолг, облигации, казна и кубышка казны, млн',unit:'млн',series:[
      ['Госдолг',ptsFrom(S['a.debt'],M)],['Иностранные облигации',ptsFrom(S['a.bonds_abroad'],M)],
      ['Казна',ptsFrom(S['w.treasury']||S['a.treasury'],M)],['Кубышка казны (trm)',ptsFrom(S['a.trm'],M)]
    ]});
  }else{
    if(metricPills)metricPills.hidden=true;
    const dep=e.deposits, ln=e.loans, cap=e.bkcap, cbd=lastVal(cc.cbdebt);
    const rsrc=DATA.rate_src_labels[Math.round(e.rate_src||0)]||'Не задан';
    const std=DATA.std_labels[Math.round(e.std||0)]||'—';
    document.getElementById('banksKpis').innerHTML=kpiHtml([
      ['L/D (кредиты/вклады)',dep?fpct((ln||0)/dep):'—',`${fm(ln)} / ${fm(dep)}`],
      ...accountKpis(k=>cc[k]),
      ['Капитал / Вклады',dep?fpct((cap||0)/dep):'—',`капитал ${fm(cap)}`],
      ['Долг ЦБ (cbdebt)',fm(cbd),`Стандарт: ${std}`],
      ['Ключевая / Межбанк / Сув.',`${fpct(e.base_rate,2)} / ${fpct(e.ib_rate,2)} / ${fpct(e.grate,2)}`,rsrc],
      ['Госдолг / Казна',`${fm(e.debt)} / ${fm(e.treasury)}`,e.gdp?fpct((e.debt||0)/e.gdp)+' ВВП':''],
      ['Кубышка казны (trm)',fm(e.trm),`Доход/Расх: ${fm(e.inc)}/${fm(e.exp)}`],
    ]);
    drawChart('ch_bk_bal',{title:`Банки — ${CUR}: вклады, кредиты, капитал и долг ЦБ, млн`,unit:'млн',series:[
      ['Вклады',ptsFrom(cc.deposits,M)],['Кредиты',ptsFrom(cc.loans,M)],
      ['Капитал банков',ptsFrom(cc.bkcap,M)],['Долг ЦБ',ptsFrom(cc.cbdebt,M)]
    ]});
    drawChart('ch_bk_ratios',{title:`Коэффициенты банков — ${CUR}: L/D и Капитал/Вклады, %`,unit:'%',series:[
      ['L/D (%)',ratioPts(cc.loans,cc.deposits,100)],['Капитал / Вклады (%)',ratioPts(cc.bkcap,cc.deposits,100)]
    ]});
    const nomSer=[];
    if(cc.base_rate)nomSer.push(['Ключевая ЦБ (base_rate)',ptsFrom(cc.base_rate,100)]);
    if(cc.grate)nomSer.push(['Суверенная (grate)',ptsFrom(cc.grate,100)]);
    if(cc.ib_rate)nomSer.push(['Межбанк (ib_rate)',ptsFrom(cc.ib_rate,100)]);
    drawChart('ch_bk_rates_nom',{title:`Номинальные ставки — ${CUR}, % год.`,unit:'% год.',series:nomSer});
    drawChart('ch_bk_rates_sp',{title:`Банковские ставки и спред — ${CUR}, % год.`,unit:'% год.',series:[
      ['Кредитная (lrate)',ptsFrom(cc.lrate,100)],['Депозитная (dep_rate)',ptsFrom(cc.dep_rate,100)],
      ['Спред',diffPts(cc.lrate,cc.dep_rate,100)]
    ]});
    drawChart('ch_bk_state',{title:`Госдолг, казна и кубышка казны (trm) — ${CUR}, млн`,unit:'млн',series:[
      ['Госдолг',ptsFrom(cc.debt,M)],['Казна',ptsFrom(cc.treasury,M)],
      ['Иностранные облигации',ptsFrom(cc.bonds_abroad,M)],['Кубышка казны (trm)',ptsFrom(cc.trm,M)]
    ]});
  }

  // Bank books table
  const bkEl=document.getElementById('banksBooksBox');
  if(isW){
    const rows=DATA.countries.slice(0,40).map(c=>{
      const d=DATA.end[c]||{};
      const ld=(d.deposits&&d.loans!=null)?(d.loans/d.deposits):null;
      const cd=(d.deposits&&d.bkcap!=null)?(d.bkcap/d.deposits):null;
      return {c,tg:DATA.tags[c]||'',d,ld,cd};
    });
    let h='<h3>Сводка банков и госдолга по странам (конец прогона)</h3><div class="tw"><table><thead><tr><th>Страна</th><th>Стандарт / ЦБ</th><th class="n">Вклады</th><th class="n">Кредиты</th><th class="n">L/D</th><th class="n">Кап/Вкл</th><th class="n">Ключ. / Сув.</th><th class="n">Госдолг</th><th class="n">Кубышка казны</th></tr></thead><tbody>';
    rows.forEach((r,i)=>{
      const st=DATA.std_labels[Math.round(r.d.std||0)]||'—';
      const rs=DATA.rate_src_labels[Math.round(r.d.rate_src||0)]||'—';
      h+=`<tr${i>=15?' class="xrow" hidden':''}><td><b>${escH(r.c)}</b> <code>${escH(r.tg)}</code></td><td style="font-size:11.5px">${escH(st)} · ${escH(rs)}</td><td class="n">${fm(r.d.deposits)}</td><td class="n">${fm(r.d.loans)}</td><td class="n">${fpct(r.ld,1)}</td><td class="n">${fpct(r.cd,1)}</td><td class="n">${fpct(r.d.base_rate,2)} / ${fpct(r.d.grate,2)}</td><td class="n">${fm(r.d.debt)}</td><td class="n">${fm(r.d.trm)}</td></tr>`;
    });
    h+='</tbody></table></div>'+(rows.length>15?`<button type="button" class="more-btn" data-tot="${rows.length}">Показать все (${rows.length})</button>`:'');
    bkEl.innerHTML=h;
  }else{
    const books=(DATA.bk_last||{})[CUR]||[];
    if(!books.length){bkEl.innerHTML='<div class="empty">Нет данных книг банков (EFJ|bank_book) для этой страны.</div>';}
    else{
      let h=`<h3>Книги банков — ${escH(CUR)} (последний месяц, EFJ|bank_book)</h3><div class="tw"><table><thead><tr><th>Тип</th><th class="n">Уровни</th><th class="n">Капитал</th><th class="n">Вклады</th><th class="n">Потреб. кр.</th><th class="n">Дел. кр.</th><th class="n">Долг ЦБ</th><th class="n">Облигации</th><th class="n">Касса</th><th class="n">Списания</th><th class="n">Деп./Кред. %</th></tr></thead><tbody>`;
      books.forEach(b=>{
        h+=`<tr><td><code>${escH(b.kind)} #${b.id??"—"} · ${escH(b.status||"unknown")}${b.local?" · местная":""}</code></td><td class="n">${fx(b.levels)}</td><td class="n">${fm(b.cap)}</td><td class="n">${fm(b.dep)}</td><td class="n">${fm(b.cc)}</td><td class="n">${fm(b.bc)}</td><td class="n">${fm(b.cbd)}</td><td class="n">${fm(b.bonds)}</td><td class="n">${fm(b.cash)}</td><td class="n">${fm(b.woff)}</td><td class="n">${fpct(b.rate,2)} / ${fpct(b.lrate,2)}</td></tr>`;
      });
      h+='</tbody></table></div>';
      bkEl.innerHTML=h;
    }
  }
  wireExpandables(bkEl);
}

// =========================================================================
// TAB 7: ВНЕШНИЙ КОНТУР
// =========================================================================
function renderIntl(){
  const lbl=getScopeLabel(), S=DATA.S, M=1e-6, isW=(CUR==='WORLD');
  const cc=isW?{}:(DATA.C[CUR]||{});
  document.getElementById('intlTitle').textContent='7. Внешний контур: курсы, золотое покрытие, клиринг, союзы и филиалы — '+lbl;
  const fxPills=document.getElementById('ratesFxPills');

  if(isW){
    if(fxPills)fxPills.hidden=false;
    if(CUR_FX_METRIC==='strength'){
      drawChart('ch_intl_fx',{title:'Отклонение курса от паритета (strength) — топ-6 держав',unit:'× паритет',freeY:true,
        refLines:[{val:1,label:'паритет 1.00',col:'--mut'}],
        series:DATA.big.slice(0,6).map(c=>[c,ptsFrom((DATA.C[c]||{}).fx_strength,1)])
      });
    }else{
      drawChart('ch_intl_fx',{title:'Золотое / резервное покрытие (cover) — топ-6 держав',unit:'доля',
        refLines:[{val:0.4,label:'ориентир 0.40',col:'--ok'},{val:0.25,label:'тревога 0.25',col:'--bad'}],
        series:DATA.big.slice(0,6).map(c=>[c,ptsFrom((DATA.C[c]||{}).cover,1)])
      });
    }
    drawChart('ch_intl_clr',{title:'Международный клиринг мира (EFN|WORLD), тыс.',unit:'тыс.',series:[
      ['Пересланный металл',ptsFrom(S['n.metal'],1e-3)],['Отложенные треб. (debt)',ptsFrom(S['n.debt'],1e-3)],
      ['Неоплачено (unpaid)',ptsFrom(S['n.unpaid'],1e-3)],['Зачёт (x)',ptsFrom(S['n.x'],1e-3)]
    ]});
    document.getElementById('trade_axes').textContent='По горизонтали — месяцы, по вертикали — экспорт, импорт и величина потока Юма в миллионах. Модуль потока показывает объём без направления.';
    drawChart('ch_intl_trade',{title:'Мировая торговля и потоки Юма (EFG|WORLD), млн',unit:'млн',series:[
      ['Мировой экспорт',ptsFrom(S['g.wexp'],M)],['Мировой импорт',ptsFrom(S['g.wimp'],M)],
      ['Поток Юма (|hume|)',ptsFrom(S['g.hume_abs'],M)]
    ]});
  }else{
    if(fxPills)fxPills.hidden=true;
    drawChart('ch_intl_fx',{title:`Курс к паритету (strength) и покрытие (cover) — ${CUR}`,unit:'коэфф.',freeY:true,
      refLines:[{val:1,label:'паритет 1.00',col:'--mut'}],
      series:[['Курс (strength)',ptsFrom(cc.fx_strength,1)],['Покрытие (cover)',ptsFrom(cc.cover,1)]]
    });
    drawChart('ch_intl_clr',{title:`Клиринг страны — ${CUR}, тыс.`,unit:'тыс.',series:[
      ['Металл (clr_metal)',ptsFrom(cc.fx_clr_metal,1e-3)],['Поток Юма (clr_hume)',ptsFrom(cc.fx_clr_hume,1e-3)],
      ['Оплачено (clr_paid)',ptsFrom(cc.fx_clr_paid,1e-3)],['Получено (clr_got)',ptsFrom(cc.fx_clr_got,1e-3)],
      ['Отложено в долг',ptsFrom(cc.fx_clr_debt,1e-3)]
    ]});
    document.getElementById('trade_axes').textContent='По горизонтали — месяцы, по вертикали — объём пересылки металла и взаимозачёта в тысячах по миру.';
    drawChart('ch_intl_trade',{title:'Международный клиринг мира (контекст, EFN|WORLD), тыс.',unit:'тыс.',series:[
      ['Пересланный металл',ptsFrom(S['n.metal'],1e-3)],['Зачёт (x)',ptsFrom(S['n.x'],1e-3)]
    ]});
  }

  // Branches table
  const brEl=document.getElementById('intlBranchBox');
  const brs=(DATA.br_last||[]).filter(r=>isW||r.host===CUR||r.parent===DATA.tags[CUR]);
  if(brs.length){
    let h='<h3>Трансграничные филиалы банков (EFK|branch_month)</h3><div class="tw"><table><thead><tr><th>Страна пребывания</th><th>Головной (тег)</th><th>Тип</th><th>Компания</th><th class="n">Вклады</th><th class="n">Кредиты (cc+bc)</th><th class="n">Капитал</th><th class="n">Приход / Выпл. (зол.)</th></tr></thead><tbody>';
    brs.forEach((r,i)=>{
      h+=`<tr${i>=15?' class="xrow" hidden':''}><td>${escH(r.host)}</td><td><code>${escH(r.parent)}</code></td><td>${escH(r.parent_kind)}</td><td>${escH(r.company)}</td><td class="n">${fm(r.dep)}</td><td class="n">${fm((r.cc||0)+(r.bc||0))}</td><td class="n">${fm(r.cap)}</td><td class="n">${fx(r.inc)} / ${fx(r.exp)}</td></tr>`;
    });
    h+='</tbody></table></div>'+(brs.length>15?`<button type="button" class="more-btn" data-tot="${brs.length}">Показать все (${brs.length})</button>`:'');
    brEl.innerHTML=h;
    wireExpandables(brEl);
  }else{
    brEl.innerHTML='<div class="empty">Иностранных филиалов банков для выбранного субъекта не зафиксировано.</div>';
  }
}

// =========================================================================
// TAB 8: КРИЗИСЫ И ИНСТИТУТЫ
// =========================================================================
function renderCrises(){
  const lbl=getScopeLabel(), S=DATA.S, isW=(CUR==='WORLD');
  const cc=isW?{}:(DATA.C[CUR]||{});
  document.getElementById('crTitle').textContent='8. Кризисы, доверие, радикализация и институты — '+lbl;

  if(isW){
    drawChart('ch_cr_trust',{title:'Доверие к деньгам мира (trust, 0..1)',unit:'0..1',yMin:0,yMax:1,
      refLines:[{val:0.65,label:'дефолт и доверие 0.65',col:'--bad'}],
      series:[['Средневзвешенное (по ВВП)',ptsFrom(S['a.trust_w'],1)],['Минимум среди мажоров',ptsFrom(S['a.trust_min'],1)]]
    });
    drawChart('ch_cr_rad',{title:'Радикалы мира (% нас., взв. по ВВП) и число стран в панике',unit:'% / шт.',series:[
      ['Радикалы (%)',ptsFrom(S['a.rad_w'],100)],['Стран в панике (шт.)',ptsFrom(S['a.panic_cnt'],1)],
      ['Стран в кранче (шт.)',ptsFrom(S['a.crunch_cnt'],1)],['Компаний в дистрессе',ptsFrom(S['a.co_distress'],1)]
    ]});
  }else{
    drawChart('ch_cr_trust',{title:`Доверие к деньгам (trust, 0..1) — ${CUR}`,unit:'0..1',yMin:0,yMax:1,
      refLines:[{val:0.65,label:'дефолт и доверие 0.65',col:'--bad'}],
      series:[['Доверие (trust)',ptsFrom(cc.trust,1)]]
    });
    drawChart('ch_cr_rad',{title:`Радикалы, лоялисты (%) и дистресс — ${CUR}`,unit:'% / шт.',series:[
      ['Радикалы (%)',ptsFrom(cc.radical,100)],['Лоялисты (%)',ptsFrom(cc.loyalist,100)],
      ['Компаний в дистрессе',ptsFrom(cc.co_distress,1)]
    ]});
  }

  const scopeRows=DATA.crises.filter(r=>isW||r[1]===CUR);
  const labels={bank_minor:'Малые крахи (журнал)',crunch_solo:'Сжатие без паники',crunch_panic:'Сжатие с паникой',crunch_confirmed:'Подтверждено без паники',default_raw:'Входы в дефолт',parity_raw:'Шаги паритета',panic:'Паника',bank_fail:'Банкротство банка',bank_loss:'Потери вкладчиков',default:'Эпизод дефолта',bankruptcy_declared:'Банкротство страны',std_switch:'Смена стандарта',parity:'Кампания паритета',crisis_fx:'Валютный кризис',rev:'Революция/сецессия',xch_freeze:'Заморозка биржи',je:'Дневник ld_je / FORK-40'};
  const cnts={};let totCbLoss=0;
  scopeRows.forEach(r=>{cnts[r[2]]=(cnts[r[2]]||0)+1;if(r[5]!=null&&isFinite(r[5]))totCbLoss+=r[5];});
  if(DATA.cycle){
    const full=DATA.cycle[CUR]||{};
    Object.assign(cnts,full);
    totCbLoss=full.cb_loss||0;
  }
  const sumEl=document.getElementById('crisisSummary');
  if(sumEl){
    const keys=['bank_fail','bank_minor','crunch_solo','crunch_panic','crunch_confirmed','default_raw','parity_raw','panic','bank_loss','bankruptcy_declared','default','crisis_fx','std_switch','parity','je','rev','xch_freeze'];
    const parts=keys.filter(k=>cnts[k]).map(k=>`<span class="badge ${['bank_fail','bank_loss','bankruptcy_declared','crisis_fx'].includes(k)?'b-bad':'b-warn'}">${escH(labels[k]||k)}: ${cnts[k]}</span>`);
    if(cnts.bank_fail||cnts.bank_minor)parts.push(`<span class="badge b-info">Убыток ЦБ (cb_loss): ${fm(totCbLoss)}</span>`);
    sumEl.innerHTML=parts.length?parts.join(' '):'<span class="badge b-ok">Шоков за период не зафиксировано</span>';
  }
  const tb=document.getElementById('crisisBody'), crBtn=document.getElementById('crisisMore');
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

// =========================================================================
// TAB 9: ПРОВЕРКИ И CPU
// =========================================================================
function renderChecks(){
  const S=DATA.S, M=1e-6;
  drawChart('ch_leak_other',{title:'«Прочее» мира (w.other) и выкуп уровней, млн',unit:'млн',series:[
    ['w.other',ptsFrom(S['w.other'],M)],['w.other_tr',ptsFrom(S['w.other_tr'],M)],
    ['Выкуп уровней пулом',ptsFrom(S['l.lvl_pool'],M)],['Выкуп казной',ptsFrom(S['l.lvl_tr'],M)]
  ]});
  drawChart('ch_leak_gap',{title:'Накопленный дрейф движка (eng_gap) vs разрыв рынка (mkt_gap), млн',unit:'млн',series:[
    ['Дрейф движка (EFR)',cumPts(S['r.eng_gap'],M)],['Разрыв рынка ванили (EFM)',cumPts(S['r.mkt_gap'],M)]
  ]});
  drawChart('ch_mrest',{title:'Сверка физической массы металла мира (норма = 0)',unit:'ед.',series:[
    ['rest_g (золото)',ptsFrom(S['m.rest_g'],1)],['rest_s (серебро)',ptsFrom(S['m.rest_s'],1)]
  ]});
  drawChart('ch_spd',{title:'Скорость прогона (реальных секунд на игровой месяц)',unit:'с/мес',series:[
    ['Секунд на месяц',S['spd']||[]]
  ]});
  drawChart('ch_ops',{title:'Рост числа объектов модели (1-й год = 1,00)',unit:'×',series:DATA.ops_idx||[]});
  renderProfile();
}

function renderProfile(){
  const el=document.getElementById('profContainer');
  if(!el)return;
  if(!DATA.profile){
    el.innerHTML='<div class="empty">Файл <code>profile.csv</code> не передан и не найден рядом с логом. Запустите с <code>--profile path/to/profile.csv</code>.</div>';
    return;
  }
  const P=DATA.profile, M=P.meta||{};
  let html=`<div class="kpis">
    <div class="kpi"><div class="kl">Файл профиля</div><div class="kv" style="font-size:.9rem">${escH(M.file||'profile.csv')}</div><div class="ks">${M.ticks_estimated?'~'+M.ticks+' тиков (из '+M.ticks/4+' дн.)':M.capture_s+' с · '+M.ticks+' тиков'}</div></div>
    <div class="kpi"><div class="kl">Планировщик (zz_ef_sched_day)</div><div class="kv">${fms(M.sched_root_ms)} мс/тик</div><div class="ks">корень цикла форка</div></div>
    <div class="kpi"><div class="kl">Форк в корне (ld_*)</div><div class="kv">${fms(M.fork_root_ms)} мс/тик</div><div class="ks">${fx(M.fork_pct)}% от всех скриптов (${fms(M.total_incl_ms)} мс/тик)</div></div>
    <div class="kpi"><div class="kl">Ваниль / PSC в корне</div><div class="kv">${fms(M.vanilla_root_ms)} / ${fms(M.psc_root_ms)} мс/тик</div><div class="ks">inclusive по корневым вызовам</div></div>
  </div>`;

  if(CUR_PROF_VIEW==='overview'){
    const subs=P.sched_subsystems||[];
    const maxS=Math.max(...subs.map(r=>r.incl_ms||0),0.01);
    html+='<h4 class="prof-sub-h">10 корневых подсистем планировщика (<code>ld_sched_*</code>)</h4><div style="margin:6px 0 12px">';
    subs.forEach(r=>{
      if(r.captured===false){
        html+=`<div class="bar-row"><div><code>${escH(r.sub)}</code> <span style="font-size:11px;color:var(--mut)">(${escH(r.loc)})</span><div style="font-size:11.5px;color:var(--mut)">${escH(r.desc)}</div></div><div class="bar-track"><div class="bar-fill" style="width:0%;background:var(--mut)"></div></div><div class="n" style="font-family:var(--mono);text-align:right;color:var(--mut)">не снято</div></div>`;
        return;
      }
      const v=r.incl_ms||0, w=Math.max(1,100*v/maxS);
      html+=`<div class="bar-row"><div><code>${escH(r.sub)}</code> <span style="font-size:11px;color:var(--mut)">(${escH(r.loc)})</span><div style="font-size:11.5px;color:var(--mut)">${escH(r.desc)}</div></div><div class="bar-track"><div class="bar-fill bar-fork" style="width:${w.toFixed(1)}%"></div></div><div class="n" style="font-family:var(--mono);text-align:right"><b>${fms(v)} мс/тик</b> (${fx(r.pct_sched)}%)</div></div>`;
    });
    html+='</div>';
    const fhot=P.fork_hotspots||[];
    if(fhot.length){
      html+='<h4 class="prof-sub-h">Топ-15 самых тяжёлых строк форка (ld_*)</h4><div class="tw"><table><thead><tr><th>Файл:строка</th><th>Метрика</th><th class="n">мс/тик</th><th class="n">Вызовы</th><th>Расшифровка</th></tr></thead><tbody>';
      fhot.forEach(r=>{
        const ms=r.metric==='excl'?r.excl_ms:r.incl_ms;
        html+=`<tr><td><code>${escH(r.file)}:${escH(r.line)}</code></td><td><span class="badge b-info">${escH(r.metric)}</span></td><td class="n"><b>${fms(ms)}</b></td><td class="n">${r.calls}</td><td style="font-size:12px">${escH(r.desc)}</td></tr>`;
      });
      html+='</tbody></table></div>';
    }
    const vtop=P.vanilla_top5_incl||[];
    if(vtop.length){
      html+='<h4 class="prof-sub-h">Топ-5 ванили (для сравнения)</h4><div class="tw"><table><thead><tr><th>Файл:строка</th><th class="n">Incl мс/тик</th><th class="n">% корня</th><th>Расшифровка</th></tr></thead><tbody>';
      vtop.forEach(r=>{
        html+=`<tr><td><code>${escH(r.file)}:${escH(r.line)}</code></td><td class="n">${fms(r.incl_ms)}</td><td class="n">${fx(r.pct)}%</td><td style="font-size:12px">${escH(r.desc)}</td></tr>`;
      });
      html+='</tbody></table></div>';
    }
  }else if(CUR_PROF_VIEW==='callees'||CUR_PROF_VIEW==='callers'){
    const rows=P[CUR_PROF_VIEW]||[], isEx=(CUR_PROF_VIEW==='callers');
    html+=`<div class="tw"><table><thead><tr><th>Категория</th><th>Файл:строка</th><th>Имя</th><th class="n">${isEx?'Excl':'Incl'} мс/тик</th><th class="n">%</th><th class="n">Вызовы</th><th>Расшифровка</th></tr></thead><tbody>`;
    rows.forEach(r=>{
      html+=`<tr><td><span class="badge ${r.cat==='Форк'?'b-info':'b-warn'}">${escH(r.cat)}</span></td><td><code>${escH(r.file)}:${escH(r.line)}</code></td><td><code>${escH(r.name)}</code></td><td class="n"><b>${fms(isEx?r.excl_ms:r.incl_ms)}</b></td><td class="n">${fx(r.pct)}%</td><td class="n">${r.calls}</td><td style="font-size:12px">${escH(r.desc)}</td></tr>`;
    });
    html+='</tbody></table></div>';
  }else if(CUR_PROF_VIEW==='by_file'){
    const rows=P.by_file||[];
    html+='<div class="tw"><table><thead><tr><th>Категория</th><th>Файл</th><th class="n">Incl мс/тик</th><th class="n">Excl мс/тик</th><th class="n">Вызовы</th><th>Расшифровка</th></tr></thead><tbody>';
    rows.forEach(r=>{
      html+=`<tr><td><span class="badge ${r.cat==='Форк'?'b-info':'b-warn'}">${escH(r.cat)}</span></td><td><code>${escH(r.file)}</code></td><td class="n">${fms(r.incl_ms)}</td><td class="n">${fms(r.excl_ms)}</td><td class="n">${r.calls}</td><td style="font-size:12px">${escH(r.desc)}</td></tr>`;
    });
    html+='</tbody></table></div>';
  }
  el.innerHTML=html;
}

// =========================================================================
// Event Wiring & Boot
// =========================================================================
document.querySelectorAll('nav.tabs button').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('nav.tabs button').forEach(b=>b.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p=>p.classList.remove('active'));
    btn.classList.add('active');
    CUR_TAB=btn.dataset.tab;
    document.getElementById('tab_'+CUR_TAB).classList.add('active');
    renderActiveTab();
  });
});
document.querySelectorAll('#assetPills button').forEach(btn=>btn.addEventListener('click',()=>{
  CUR_ASSET=btn.dataset.asset; renderMoney();
}));
document.querySelectorAll('#xchPills button').forEach(btn=>btn.addEventListener('click',()=>{
  document.querySelectorAll('#xchPills button').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active'); CUR_XCH=btn.dataset.xch; renderMarkets();
}));
document.querySelectorAll('#crisisPills button').forEach(btn=>btn.addEventListener('click',()=>{
  document.querySelectorAll('#crisisPills button').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active'); CUR_CRISIS_TYPE=btn.dataset.ctype; renderCrises();
}));
document.querySelectorAll('#profPills button').forEach(btn=>btn.addEventListener('click',()=>{
  document.querySelectorAll('#profPills button').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active'); CUR_PROF_VIEW=btn.dataset.pview; renderProfile();
}));
document.querySelectorAll('#ratesMetricPills button').forEach(btn=>btn.addEventListener('click',()=>{
  document.querySelectorAll('#ratesMetricPills button').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active'); CUR_RATE_METRIC=btn.dataset.rmetric; renderBanks();
}));
document.querySelectorAll('#ratesFxPills button').forEach(btn=>btn.addEventListener('click',()=>{
  document.querySelectorAll('#ratesFxPills button').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active'); CUR_FX_METRIC=btn.dataset.fxmetric; renderIntl();
}));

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
  CUR_XCH=DATA.xlist&&DATA.xlist.length?DATA.xlist[0]:'';
  initCountrySelector();
  wireExpandables(document);
  selectCountry('WORLD');
}
boot();
"""


def _build_html_with_payload(D, base, title, c_work, eff_c_work, bk_last_work, co_top_work, detail_mode):
    S = D['S']
    t = S['t']
    chk = D['chk']
    saves = D.get('saves')
    title = title or f'Отчёт прогона {D["run"]}'

    # Traffic lights 0/0
    fe = sum(n for f, n in D['err'] if fork_error(f))
    tot_err = sum(n for _, n in D['err'])
    bk_ok = chk.get('bank_sum_bad', 0) == 0 and chk.get('diff', 0) <= 0.01 and chk.get('mdiff', 0) <= 0.01
    br_ok = chk.get('branch_bad', 0) == 0 and chk.get('branch_diff', 0) <= 0.01
    met_ok = chk.get('efq', 0) == 0 and chk.get('mrest_g', 0) < 1.0 and chk.get('mrest_s', 0) < 1.0
    efi_ok = chk.get('efi_bad_n', 0) == 0
    err_ok = fe == 0
    save_ok = True if not saves else all(r.get('diff', 0) == 0 for r in saves['reconciliation'])

    bk_badge = f'{chk.get("bank_sum_bad", 0)} / {chk.get("bank_sum_n", 0)}'
    br_badge = f'{chk.get("branch_bad", 0)} / {chk.get("branch_n", 0)}'
    met_badge = f'{chk.get("efq", 0)} / 0' if met_ok else f'{chk.get("efq", 0)} EFQ'
    efi_badge = f'{chk.get("efi_bad_n", 0)} / {chk.get("efi_n", 0)}'

    w_leak = D['mkt_world'][0] if D.get('mkt_world') else None
    w_gap = D['mkt_world'][1] if D.get('mkt_world') else None

    def cap_rows(rows_list, limit=15):
        out_r = []
        for idx_r, tr in enumerate(rows_list):
            if idx_r >= limit:
                tr = tr.replace('<tr>', '<tr class="xrow" hidden>', 1)
            out_r.append(tr)
        btn = f'<button type="button" class="more-btn" data-tot="{len(rows_list)}">Показать все ({len(rows_list)})</button>' if len(rows_list) > limit else ''
        return ''.join(out_r), btn

    # Turning points table (Tab 1)
    tps = compute_turning_points(D)
    tp_html = ''.join(
        f'<tr><td><code>{esc(tp["date"])}</code></td><td><b>{esc(tp["metric"])}</b></td>'
        f'<td class="n">{fmt(tp["before"])}</td><td class="n">{fmt(tp["after"])}</td>'
        f'<td class="n">{("+" if tp["change"] > 0 else "")}{tp["change"]:.2f}{" п.п." if tp["is_abs"] else "%"}</td></tr>'
        for tp in tps
    ) or '<tr><td colspan="5" class="empty">Резких переломов за период не выявлено.</td></tr>'

    metrics = audit_series(D)
    annual = audit_years(t, metrics)

    def audit_table(columns):
        head = ''.join(f'<th class="n">{esc(label)}</th>' for _, label in columns)
        rows = []
        for year, row in sorted(annual.items()):
            cells = ''.join(f'<td class="n">{fmt(row.get(key))}</td>' for key, _ in columns)
            rows.append(f'<tr><td>{year}</td>{cells}</tr>')
        return (f'<div class="tw"><table><thead><tr><th>Год</th>{head}</tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table></div>')

    macro_table = audit_table([
        ('gdp_local', 'ВВП, местные валюты'), ('gdp_gold', 'ВВП в золоте'), ('fx_coverage_pct', 'Охват курса, %'),
        ('cpi', 'CPI'), ('real_gdp', 'Реальный ВВП'), ('population', 'Население'),
        ('real_gdp_per_capita', 'Реальный на душу')])
    bank_table = audit_table([
        ('bankm', 'Металл'), ('cash', 'Касса книг'), ('bc', 'BC'), ('cc', 'CC'), ('dep', 'Вклады'),
        ('cbd', 'Долг перед ЦБ'), ('bkcap', 'Капитал'), ('bonds', 'Облигации'),
        ('inv', 'Инвестиции'), ('cash_dep_pct', 'Металл / вклады, %'),
        ('bkcap_dep_pct', 'Капитал / вклады, %'), ('ld_total_pct', '(BC + CC) / dep, %'), ('ld_bc_pct', 'BC / dep, %')])
    account_table = audit_table([
        ('cap_active', 'Действующие'), ('cap_sleep', 'Спящие'), ('cap_liq', 'Ликвидация'),
        ('cap_residual', 'Остаток'), ('pop_month', 'В бюджет POP за год'),
        ('pop_week', 'Последняя неделя'), ('bc_late', 'Просрочка бизнеса')
    ]) if 'cap_active' in metrics else ''
    stress_table = audit_table([
        ('bank_run', 'Набеги ≈'), ('bank_fail', 'Банкротства банков'), ('default', 'Эпизоды дефолта'), ('bankruptcy_declared', 'Банкротства стран'),
        ('crunch_solo', 'Сжатия без паники'), ('crunch_panic', 'Сжатия с паникой'), ('crunch_confirmed', 'Подтверждено без паники'), ('cb_loss', 'Потери ЦБ'), ('debt_gdp_pct', 'Госдолг / ВВП, %'),
        ('bonds_abroad_debt_pct', 'Иностранные облигации / долг, %')])
    market_table = audit_table([
        ('cap_m_g', 'FX (m)'), ('cap_cb_m_g', 'FX (CB)'),
        ('cap_b_g', 'B'), ('cap_f_g', 'F'), ('cap_s_g', 'S'), ('cap_e_g', 'E'),
        ('securities_cap_g', 'B/F/S/E'), ('securities_cap_gdp_pct', 'B/F/S/E / GDP, %'),
        ('market_cap', 'Капитализация'), ('market_cap_gdp_pct', 'Кап. / ВВП, %'),
        ('to_g', 'Оборот с FX'), ('turnover_cap_pct', 'Оборот / кап., %'), ('to_fx_g', 'FX'),
        ('to_s_g', 'Акции'), ('to_e_g', 'Секторы'), ('to_b_g', 'Облигации'), ('to_f_g', 'Паи'),
        ('nav_per_unit', 'NAV на пай'), ('fund_debt_equity_pct', 'Долг / капитал, %'),
        ('bank_units', 'Паи банков'), ('pop_units', 'Паи населения')])

    # Yearly comparison table (Tab 1)
    y_cols = [
        ('ВВП мира', 'a.gdp', 'last'),
        ('M2 мира', 'w.m2', 'last'),
        ('«Прочее»', 'w.other', 'last'),
        ('Пул', 'a.pool', 'last'),
        ('Капитал банков', 'w.bkcap', 'last'),
        ('Госдолг мира', 'a.debt', 'last'),
        ('Металл нас.', 'a.popm', 'last'),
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
    yr_rows_html, yr_more = cap_rows(yr_rows, limit=20)

    # Ops yearly table (Tab 9)
    oy = ops_year(S)
    oy_yrs = sorted({y for v in oy.values() for y in v})
    ops_rows = [
        f'<tr><td>{y}</td>' + ''.join(f'<td class="n">{fmt(oy[k].get(y))}</td>' for k, _ in OPS) + '</tr>'
        for y in oy_yrs
    ]
    ops_rows_html, ops_more = cap_rows(ops_rows, limit=20)

    # Exchanges table & pills (Tab 4)
    xlist = list(D['X'].keys())
    def exchange_label(c):
        return esc(c) + (' (закрыта)' if D['xend'].get(c, {}).get('_closed') else '')

    x_pills = ''.join(
        f'<button type="button" class="{"active" if i == 0 else ""}" data-xch="{esc(c)}">{exchange_label(c)}</button>'
        for i, c in enumerate(xlist)
    )
    x_rows_list = []
    for c, d in D['xend'].items():
        fr = int(d.get('freeze', 0))
        fr_html = '<span class="badge b-ok">активна</span>' if fr == 0 else (
            '<span class="badge b-warn">без биржи</span>' if fr < 0 else f'<span class="badge b-bad">заморожена ({fr})</span>'
        )
        if d.get('_closed'):
            fr_html = '<span class="badge b-warn">закрыта / до рев.</span>'
        e_split = '/'.join(fmt(d.get(f'to_e{k}_g')) for k in (1, 2, 3, 4)) if D.get('has_e_to_g') else fmt(d.get('to_e_g'))
        x_rows_list.append(
            f'<tr><td><b>{esc(c)}</b></td><td class="n">{fmt(d.get("_total"))}</td>'
            f'<td class="n">{fmt(d.get("cap_g"))}</td><td class="n">{fmt(d.get("to_s_g"))}</td>'
            f'<td class="n" style="font-size:11.5px">{e_split}</td><td class="n">{fmt(d.get("to_b_g"))} / {fmt(d.get("to_f_g"))}</td>'
            f'<td class="n">{d.get("heat", 0):.2f} / {d.get("nav", 1):.3f}</td>'
            f'<td class="n">{fmt(d.get("fund_arb"))}</td><td>{fr_html}</td></tr>'
        )
    x_rows_html, x_more = cap_rows(x_rows_list)

    # Monetary unions table (Tab 7)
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

    # Market gap vs leak_cum table (Tab 9)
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

    err_html = ''.join(
        f'<tr><td><code>{esc(f)}</code></td><td>{"<span class=\'badge b-bad\'>Форк</span>" if fork_error(f) else "<span class=\'badge b-info\'>Ваниль/мод</span>"}</td><td class="n">{n}</td></tr>'
        for f, n in (D.get('err') or [])[:20]
    ) or '<tr><td colspan="3" class="empty">Ошибок скрипта не найдено.</td></tr>'

    leak_list = [
        f'<tr><td>{esc(c)}</td><td class="n">{fmt(d.get("last"))}</td><td class="n">{fmt(d.get("other_pool"))}</td>'
        f'<td class="n">{fmt(d.get("other_tr"))}</td><td class="n">{fmt(d.get("jump"))}</td><td>{esc(d.get("jump_at", ""))}</td></tr>'
        for c, d in (D.get('leak') or {}).items()
    ]
    leak_html, leak_more = cap_rows(leak_list)
    if not leak_html:
        leak_html = '<tr><td colspan="6" class="empty">Нет данных EFJ|other.</td></tr>'

    # Pack C with delta-coded numeric palette when beneficial
    c_json = json.dumps(c_work, ensure_ascii=False, separators=(',', ':'))
    if len(c_json) > 250_000:
        packed = json.dumps(pack_country_series(c_work), ensure_ascii=False, separators=(',', ':'))
        c_z = base64.b64encode(zlib.compress(packed.encode('utf-8'), 9)).decode('ascii')
        c_payload = {}
    else:
        c_z = ''
        c_payload = c_work

    payload = dict(
        t=t,
        S=S,
        C=c_payload,
        gdp_outlier=D['gdp_outlier'],
        indices={k: metrics.get(k) for k in ('ld_total_pct', 'ld_bc_pct', 'nominal_gdp_index', 'real_gdp_index')},
        X=D['X'],
        xlist=xlist,
        big=D['big'],
        countries=D['countries'],
        tags=D['tags'],
        quick_tags=QUICK_TAGS,
        end=D['end'],
        fd_last=D['fd_last'],
        bk_last=bk_last_work,
        br_last=D['br_last'],
        co_top=co_top_work,
        eff_w=D['eff_w'],
        eff_c=eff_c_work,
        has_eff=D['has_eff'],
        has_inc_share=D.get('has_inc_share', False),
        has_e_to_g=D.get('has_e_to_g', False),
        crisis_count=sum(v for k, v in D.get('cycle', {}).get('WORLD', {}).items()
                         if not k.startswith('crunch') and not k.endswith('_raw') and k not in ('bank_minor', 'bank_run', 'cb_loss')) if 'cycle' in D else len(D['crises']),
        crises=D['crises'], cycle=D.get('cycle'), bank_end=D.get('bank_end'),
        profile=D['profile'],
        saves=saves,
        mkt_world=D['mkt_world'],
        ops_idx=ops_index(S),
        rate_src_labels=RATE_SRC_LABELS,
        std_labels=STD_LABELS,
        detail_mode=detail_mode,
    )

    data_json = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    data_z = base64.b64encode(zlib.compress(data_json, 9)).decode('ascii')

    saves_badge = f'сейвов: {saves["count"]} ({saves["dates"][-1]})' if saves else 'без сейвов'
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
      <span class="meta">{esc(D["run"])} · {chk["lines"]:,} строк · до {esc(chk["last"])} · стран: {len(D["countries"])} · {esc(saves_badge)} · режим: {esc(detail_mode)}</span>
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
  <!-- Navigation Tabs: 9 Logical Audit Tabs -->
  <nav class="tabs" role="tablist">
    <button type="button" class="active" data-tab="epoch">1. Эпоха</button>
    <button type="button" data-tab="prod">2. Производство и собственность</button>
    <button type="button" data-tab="pops">3. Население и 4 класса</button>
    <button type="button" data-tab="markets">4. Биржи и фонды</button>
    <button type="button" data-tab="money">5. Деньги и цены</button>
    <button type="button" data-tab="banks">6. Банки и государство</button>
    <button type="button" data-tab="intl">7. Внешний контур</button>
    <button type="button" data-tab="crises">8. Кризисы и институты</button>
    <button type="button" data-tab="checks">9. Проверки и CPU</button>
  </nav>

  <!-- TAB 1: ЭПОХА -->
  <section id="tab_epoch" class="panel active">
    <div class="tl-grid">
      <div class="tl-card {"ok" if bk_ok and br_ok and efi_ok else "bad"}">
        <div class="tl-lbl">Сверки 0/0 (банки / филиалы / EFI)</div>
        <div class="tl-val">{bk_badge} · {br_badge}</div>
        <div class="tl-sub">EFI bad: {efi_badge} · EFQ: {chk["efq"]} · потеряно мес.: {len(chk.get("lost") or [])}</div>
      </div>
      <div class="tl-card {"ok" if err_ok else "bad"}">
        <div class="tl-lbl">Ошибки в файлах форка</div>
        <div class="tl-val">{fe}</div>
        <div class="tl-sub">Всего ошибок с путём к файлу: {tot_err} · Банкротств банков: {len(chk["fails"])}</div>
      </div>
      <div class="tl-card {"ok" if save_ok else "bad"}">
        <div class="tl-lbl">Срезы сейвов (0% CPU)</div>
        <div class="tl-val">{saves["count"] if saves else 0}</div>
        <div class="tl-sub">{(f'Собственность diff={saves["reconciliation"][-1]["diff"]}, ур.={saves["reconciliation"][-1]["total_building_levels"]:,}' if saves else 'Не подключены (--saves)')}</div>
      </div>
      <div class="tl-card info">
        <div class="tl-lbl">Дрейф движка vs разрыв рынка</div>
        <div class="tl-val">{fmt(w_leak)}</div>
        <div class="tl-sub">gap_cum ванили: {fmt(w_gap)} (отдельно от сверок 0/0)</div>
      </div>
    </div>

    <div class="card">
      <h2 id="epochTitle">1. Эпоха: итоги периода</h2>
      <div id="epochKpis" class="kpis"></div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Макродинамика: ВВП, M2, кредиты и госдолг</h3>
        <div id="ch_ep_macro" class="chart"></div>
        <div class="note">Источники: <code>EFW|all</code> и <code>EFW|acc</code>, помесячно.<span class="formula">Рост M2 относительно ВВП показывает монетизацию экономики</span></div>
      </div>
      <div class="card">
        <h3>Скорость денег V = GDP/M2, инфляция и доверие</h3>
        <div id="ch_ep_depth" class="chart"></div>
        <div class="note">Скорость обращения <code>V = GDP / M2</code> (при M2 &gt; 0), годовая инфляция CPI (%) и доверие.<span class="formula">V = GDP / M2 · CPI = (price_t / price_{{t-12}}) − 1</span></div>
      </div>
    </div>
    <div class="card">
      <h3>Пять крупнейших переломных моментов периода (по величине месячного сдвига)</h3>
      <div class="tw"><table><thead><tr><th>Дата</th><th>Показатель</th><th class="n">До</th><th class="n">После</th><th class="n">Сдвиг</th></tr></thead><tbody>{tp_html}</tbody></table></div>
    </div>
    <div class="card">
      <h3>Реформы и технологии модернизации (из среза сейвов)</h3>
      <div id="epochReforms"></div>
    </div>
    <div class="card">
      <h3>Сводка по годам{" (этот прогон / база)" if base else ""}</h3>
      <div class="tw"><table><thead><tr><th>Год</th>{"".join(f'<th class="n">{esc(a)}</th>' for a, _, _ in y_cols)}</tr></thead><tbody>{yr_rows_html}</tbody></table></div>
      {yr_more}
    </div>
    <div class="card">
      <h3>Номинальный vs Реальный ВВП мира ({int(first_of([x for x,v in zip(t, S.get('a.gdp', [])) if v]) or 1836)} = 100)</h3>
      <div id="ch_real_gdp" class="chart"></div>
      <div class="note">База — первый месяц с ВВП. CPI накапливает взвешенную годовую инфляцию помесячно. Реальный ВВП = сумма местных ВВП × 100 / CPI. В золоте — сумма ВВП × gpm по последнему известному курсу каждой страны. Население — последний сейв к концу месяца.</div>
      {macro_table}
    </div>
  </section>

  <!-- TAB 2: ПРОИЗВОДСТВО И СОБСТВЕННОСТЬ -->
  <section id="tab_prod" class="panel">
    <div class="card">
      <h2 id="prodTitle">2. Производство и собственность</h2>
      <div id="prodKpis" class="kpis"></div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Обороты 2-го эшелона (e1..e4 / to_e_g)</h3>
        <div id="ch_prod_eto" class="chart"></div>
        <div class="note">Источник: <code>EFD|xch_month</code> (<code>e_to_g=v1/v2/v3/v4</code> на логах 27d4759e+, иначе агрегат <code>to_e_g</code>).<span class="formula">e1 Добыча · e2 Агро · e3 Пром · e4 Инфра (тыс. золотых ед.)</span></div>
      </div>
      <div class="card">
        <h3>Доля акционирования МСБ (inc_share, 0–70%)</h3>
        <div id="ch_prod_inc" class="chart"></div>
        <div class="note">Источник: <code>EFW|all</code> (<code>inc_share</code> — кэш <code>zz_ef_sec_inc</code>, ADR-0346). Зависит от законов, грамотности, технологий и публичного PM финцентров.<span class="formula">inc_share ∈ [0%, 70%] · На старых логах до 27d4759e отсутствует</span></div>
      </div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Реальная структура собственности (manor_house / financial_district / company / state / self_owned)</h3>
        <div id="prodOwnBox"></div>
        <div class="note">Источник: <code>building_ownership_manager</code> сейва (0% CPU игры).<span class="formula">Доля владельца = уровни владельца в 4 секторах / все уровни 4 секторов</span></div>
      </div>
      <div class="card">
        <h3>4 сектора МСБ (e1..e4): уровни, прибыль, дивиденды и цены</h3>
        <div id="prodSecBox"></div>
        <div class="note">Источник: <code>building_manager</code> + <code>zz_ef_sec_px_e1..4</code> сейва. Классификация нативная через <code>building_groups</code> (ADR-0346).</div>
      </div>
    </div>
    <div id="prodOwnDynBox"></div>
    <div class="card">
      <h3>Очереди строительства (кто реально строит)</h3>
      <div id="prodConstBox"></div>
      <div class="note">Источник: <code>private_queue</code> и <code>government_queue</code> сейва. Показывает активные стройки и ожидаемого владельца на дату снимка.</div>
    </div>
  </section>

  <!-- TAB 3: НАСЕЛЕНИЕ И 4 КЛАССА -->
  <section id="tab_pops" class="panel">
    <div class="card">
      <h2 id="popsTitle">3. Население и 4 класса (U / M / L / P)</h2>
      <div id="popsKpis" class="kpis"></div>
    </div>
    <div class="card">
      <h3>4 класса населения: численность, богатство, медиана, SoL и доступ к рынку</h3>
      <div id="popsClassBox"></div>
      <div class="note">Источник: <code>pops</code> сейва (крестьяне <code>P</code> выделены до группировки по strata). Право доступа к бирже и паям фондов определяется законами и технологиями (ADR-0346).</div>
    </div>
    <div class="card">
      <h3>Сравнение активов 4 классов (U / M / L / P) между собой: абсолютные величины, доли и «на душу населения»</h3>
      <div id="popsAssetCompareBox"></div>
      <div class="note">Методика оценки распределения финансовых активов между классами (как отдельными экономическими субъектами): база — <code>pop × wealth</code> из сейва и агрегаты прогона (<code>deposits</code>, <code>M0 + popm</code>, капитализация бирж <code>cap_g</code>, паи фондов <code>pop_units / equity</code>); веса доступа по классам из <code>ld_holder_losses_values.txt</code> и ADR-0346 (вклады: U=0.75, M=1.0, L=0.25, P=0.05; наличные+металл: U=0.5, M=1.0, L=1.0, P=0.85; прямой рынок акций: U=1.0, M=0.35×грамот., L=0, P=0; паи фондов до mutual_funds целиком у U, после исследования или при неизвестной технологии оценка по весам U=1.0, M=0.5, L=0.05, P=0).</div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Сбережения, вклады, кубышка (металл) и наличные (M0)</h3>
        <div id="ch_pops_sav" class="chart"></div>
        <div class="note">Источник: <code>EFW|all</code> и <code>EFW|acc</code>, помесячно. Показывает переток сбережений между наличными, вкладами и физической кубышкой.</div>
      </div>
      <div class="card">
        <h3>Потери держателей по 4 классам (EFJ|hold_loss)</h3>
        <div id="ch_pops_hl" class="chart"></div>
        <div class="note">Источник: <code>EFJ|hold_loss</code> (уровни <code>add_pop_wealth</code>). Финансовые списания передаются в ваниль адресно по 4 классам.</div>
      </div>
    </div>
  </section>

  <!-- TAB 4: БИРЖИ И ФОНДЫ -->
  <section id="tab_markets" class="panel">
    <div class="card">
      <h3>Мир по годам · капитализация и оборот в золоте</h3>
      {market_table}
      <div class="note">Оборот за год к капитализации на конец периода. ВВП в золоте. NAV на пай = капитал фондов / число паёв. Держатели — последний доступный сейв.</div>
      <h2 id="mktTitle">4. Биржи и фонды</h2>
      <div class="subpills" id="xchPills">{x_pills or '<span class="empty">Нет данных бирж</span>'}</div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Фондовый оборот биржи (акции, облигации, паи)</h3>
        <div id="ch_xch_to" class="chart"></div>
        <div class="note">Источник: <code>EFD|xch_month</code> (в тыс. зол., честный масштаб без FX). <code>to_s_g</code> — компании (1-й эшелон), <code>to_e_g</code> — акции секторов (2-й эшелон), <code>to_b_g</code> — облигации, <code>to_f_g</code> — паи фондов.</div>
      </div>
      <div class="card">
        <h3>Валютный оборот FX (<code>to_fx_g</code>)</h3>
        <div id="ch_xch_fx" class="chart"></div>
        <div class="note">Источник: <code>EFD|xch_month</code> (в тыс. зол.). Валютный обмен вынесен на отдельный график, чтобы не подавлять фондовые классы активов.</div>
      </div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Ликвидность стакана (bid_vol / ask_vol) и капитализация</h3>
        <div id="ch_xch_liq" class="chart"></div>
        <div class="note">Источник: <code>EFD|xch_month</code>. Баланс заявок покупки и продажи в агрегатном стакане O(1).</div>
      </div>
      <div class="card">
        <h3>Перегрев (heat) и NAV биржи</h3>
        <div id="ch_xch_heat" class="chart"></div>
        <div class="note"><code>heat &gt; 1,05</code> запускает фиксацию прибыли в стакане; <code>NAV</code> защищён от деления на пыль.</div>
      </div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Инвестиционные фонды (EFU): активы, капитал и плечо (debt)</h3>
        <div id="ch_mkt_funds" class="chart"></div>
        <div class="note">Источник: <code>EFU|dep</code>. Плечо (<code>debt</code> / <code>equity</code>). Арбитраж вынесен в отдельный график в реальном масштабе, чтобы не сплющивать ряды активов и капитала.</div>
      </div>
      <div class="card">
        <h3>Оборот спред-фонда (fd.arb) в реальном масштабе</h3>
        <div id="ch_mkt_arb" class="chart"></div>
        <div class="note">Источник: <code>EFU|dep</code> (<code>fd.arb</code>) и <code>EFD|xch_month</code> (<code>fund_arb</code>), в тыс. зол. без искусственного множителя <code>×100</code>.</div>
      </div>
    </div>
    <div class="card">
      <h3>Сводная таблица всех бирж (последний месяц, в золоте)</h3>
      <div class="tw"><table><thead><tr><th>Биржа</th><th class="n">Оборот прогона</th><th class="n">Капитализация</th><th class="n">1-й эш. (s)</th><th class="n">2-й эш. (e1/e2/e3/e4)</th><th class="n">Облиг. / Паи</th><th class="n">Heat / NAV</th><th class="n">Арбитраж</th><th>Статус</th></tr></thead><tbody>{x_rows_html or '<tr><td colspan="9" class="empty">Нет данных бирж.</td></tr>'}</tbody></table></div>
      {x_more}
    </div>
    <div class="card" id="mktTablesBox"></div>
  </section>

  <!-- TAB 5: ДЕНЬГИ И ЦЕНЫ -->
  <section id="tab_money" class="panel">
    <div class="card">
      <h2 id="moneyTitle">5. Деньги и цены</h2>
      <div id="moneyKpis" class="kpis"></div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Денежные агрегаты M0 / M1 / M2 / M3</h3>
        <div id="ch_m_agg" class="chart"></div>
        <div class="note">Источник: <code>EFW|acc</code> (для стран без acc-лога <code>M0</code> оценивается как <code>savings − deposits</code>).</div>
      </div>
      <div class="card">
        <h3>Инфляция CPI, реальная ставка (a.real_w) и скорость V = ВВП/M2</h3>
        <div id="ch_m_cpi" class="chart"></div>
        <div class="note">
          <span class="formula">V = ВВП / M2 · a.real_w = lrate_w − infl_w</span>
          <b>Скорость обращения денег (<code>V = ВВП / M2</code>)</b> — сколько раз за год один условный фунт денежной массы <code>M2</code> оборачивается в экономике (ориентир XIX в.: <b>1.5–2.2</b>; падение ниже <b>1.0</b> — «оседание» денег на вкладах / ловушка ликвидности; рост выше <b>3.0</b> — дефицит ликвидности / перегрев).
        </div>
      </div>
    </div>
    <div class="card">
      <h3>Закон обратного притока: погашаемые обязательства (liab_conv) vs резерв (res_conv) и кубышка</h3>
      <div id="ch_m_reflux" class="chart"></div>
      <div class="note">Кубышка населения (<code>popm</code>) показана отдельно от резерва ЦБ (<code>res_conv</code>).</div>
    </div>
    <div class="card">
      <h3>Валовые месячные потоки EFF| (без взаимогашения знаков)</h3>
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
      <div id="ch_eff_flows" class="chart"></div>
    </div>
    <div class="card" id="effTableCard"></div>
    <div class="grid2">
      <div class="card"><h3>Мировой физический баланс золота (тов/нед)</h3><div id="ch_phys_gold" class="chart"></div><div class="note">По горизонтали — месяцы, по вертикали — единицы металла в неделю. Добыча показана отдельно от заказов, поступлений и списаний.</div></div>
      <div class="card"><h3>Мировой физический баланс серебра (тов/нед)</h3><div id="ch_phys_silver" class="chart"></div><div class="note">По горизонтали — месяцы, по вертикали — единицы металла в неделю. Добыча показана отдельно от заказов, поступлений и списаний.</div></div>
    </div>
  </section>

  <!-- TAB 6: БАНКИ И ГОСУДАРСТВО -->
  <section id="tab_banks" class="panel">
    <div class="card">
      <h3>Мир по годам · баланс на конец периода</h3>
      {bank_table}
      {account_table}
      {stress_table}
      <div class="note">Металл / вклады = bankm / dep. Вклады и кредиты здесь из книг bank_book (выборка EFJ, dep, bc, cc), ниже — общие deposits и loans. Набеги оценены по началу паники, сжатия — по началу периода паники, превышения лимита или стресса компаний. События суммируются за год. Иностранные облигации могут превышать собственный долг.</div>
      <div class="kpis" id="cycleKpis"></div>
      <h2 id="banksTitle">6. Банки и государство</h2>
      <div id="banksKpis" class="kpis"></div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Баланс банков: вклады, кредиты, капитал и долг ЦБ (cbdebt)</h3>
        <div id="ch_bk_bal" class="chart"></div>
        <div class="note">Источник: <code>EFW|all</code> и <code>EFW|acc</code>, помесячно.</div>
      </div>
      <div class="card">
        <h3>Коэффициенты банков: L/D и Капитал / Вклады (bkcap/dep)</h3>
        <div id="ch_bk_ratios" class="chart"></div>
        <div class="note"><span class="formula">L/D = loans / deposits · Кап/Вкл = bkcap / deposits</span></div>
      </div>
    </div>
    <div class="grid2">
      <div class="card">
        <h3>Номинальные ставки (base_rate / grate / ib_rate)</h3>
        <div class="subpills" id="ratesMetricPills">
          <button type="button" class="active" data-rmetric="base_rate">Ключевая ЦБ (base_rate)</button>
          <button type="button" data-rmetric="grate">Суверенная (grate)</button>
          <button type="button" data-rmetric="ib_rate">Межбанк (ib_rate)</button>
        </div>
        <div id="ch_bk_rates_nom" class="chart"></div>
        <div class="note"><span class="formula">grate = базовая ставка (ЦБ или межбанк) + премия за риск</span></div>
      </div>
      <div class="card">
        <h3>Банковские ставки (lrate vs dep_rate) и спред</h3>
        <div id="ch_bk_rates_sp" class="chart"></div>
        <div class="note"><span class="formula">Спред = lrate − dep_rate (ориентир спокойного 1836: 1,5–2,5 п.п.)</span></div>
      </div>
    </div>
    <div class="card">
      <h3>Государство: госдолг, облигации, казна и кубышка казны (trm / hoard_tr)</h3>
      <div id="ch_bk_state" class="chart"></div>
    </div>
    <div class="card" id="banksBooksBox"></div>
  </section>

  <!-- TAB 7: ВНЕШНИЙ КОНТУР -->
  <section id="tab_intl" class="panel">
    <div class="card">
      <h2 id="intlTitle">7. Внешний контур</h2>
      <div class="subpills" id="ratesFxPills">
        <button type="button" class="active" data-fxmetric="strength">Курс к паритету (strength)</button>
        <button type="button" data-fxmetric="cover">Золотое покрытие (cover)</button>
      </div>
      <div id="ch_intl_fx" class="chart"></div>
      <div class="note"><code>strength = 1,00</code> — паритет; выход за золотые точки запускает пересылку металла. <code>cover = res_conv / liab_conv</code> (ориентир 0,40; порог тревоги 0,25).</div>
    </div>
    <div class="grid2">
      <div class="card"><h3>Клиринг (металл, зачёт, отложенные требования)</h3><div id="ch_intl_clr" class="chart"></div></div>
      <div class="card"><h3>Мировая торговля и потоки Юма (EFG|WORLD)</h3><div id="ch_intl_trade" class="chart"></div><div class="note" id="trade_axes"></div></div>
    </div>
    <div class="card" id="intlBranchBox"></div>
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

  <!-- TAB 8: КРИЗИСЫ И ИНСТИТУТЫ -->
  <section id="tab_crises" class="panel">
    <div class="card"><h2 id="crTitle">8. Кризисы и институты</h2></div>
    <div class="grid2">
      <div class="card">
        <h3>Доверие к деньгам (trust, шкала 0..1)</h3>
        <div id="ch_cr_trust" class="chart"></div>
        <div class="note">При дефолте доверие ниже <code>0,65</code> ускоряет панику. Иначе требуется шесть недель непрерывного дефолта. Падение доверия увеличивает цель кубышки и риск набегов.</div>
      </div>
      <div class="card">
        <h3>Радикалы (%), паники и кредитное сжатие (credit_crunch)</h3>
        <div id="ch_cr_rad" class="chart"></div>
        <div class="note">Сопоставляет долю радикалов в ванили с числом стран в панике и дистрессе компаний.</div>
      </div>
    </div>
    <div class="card">
      <p>Входы в дефолт с интервалом до трёх месяцев образуют эпизод. Каждое банкротство страны учитывается отдельно.
      Последовательные месяцы изменения паритета образуют кампанию. Малые крахи сохранены в журнале потерь.
      Сжатия разделены по наличию паники на старте. Отдельно показаны периоды без паники с двумя месяцами стресса
      подряд или падением кредитов на 5 % за квартал при полном охвате книг.</p>
      <h3>Хронология кризисов (bank_fail, panic, default_enter, bankruptcy_declared, default_dip, crisis_fx, дневники ld_je_*)</h3>
      <div id="crisisSummary" style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px"></div>
      <div class="subpills" id="crisisPills">
        <button type="button" class="active" data-ctype="all">Все события</button>
        <button type="button" data-ctype="bank_fail">Банкротства банков</button>
        <button type="button" data-ctype="panic">Паники</button>
        <button type="button" data-ctype="bank_loss">Потери вкладчиков</button>
        <button type="button" data-ctype="default">Эпизод дефолта</button>
        <button type="button" data-ctype="bankruptcy_declared">Банкротство страны</button>
        <button type="button" data-ctype="crisis_fx">Валютный кризис</button>
        <button type="button" data-ctype="std_switch">Смены стандарта</button>
        <button type="button" data-ctype="parity">Кампании паритета</button>
        <button type="button" data-ctype="je">Дневники</button>
        <button type="button" data-ctype="rev">Революции</button>
      </div>
      <div class="tw"><table><thead><tr><th>Дата</th><th>Страна</th><th>Тип</th><th class="n">Убыток ЦБ (cb_loss)</th><th>Подробности</th></tr></thead><tbody id="crisisBody"></tbody></table></div>
      <button type="button" id="crisisMore" class="more-btn" hidden></button>
    </div>
  </section>

  <!-- TAB 9: ПРОВЕРКИ И CPU -->
  <section id="tab_checks" class="panel">
    {policy_table(chk)}
    <div class="tl-grid">
      <div class="tl-card {"ok" if bk_ok else "bad"}">
        <div class="tl-lbl">EFJ bank_sum (0/0)</div>
        <div class="tl-val">{bk_badge}</div>
        <div class="tl-sub">max |diff|={chk["diff"]:.2f} · max |map_diff|={chk["mdiff"]:.2f}</div>
      </div>
      <div class="tl-card {"ok" if br_ok else "bad"}">
        <div class="tl-lbl">EFK branch (0/0)</div>
        <div class="tl-val">{br_badge}</div>
        <div class="tl-sub">max |host/home_diff|={chk.get("branch_diff", 0):.4f}</div>
      </div>
      <div class="tl-card {"ok" if met_ok else "bad"}">
        <div class="tl-lbl">Металл mrest / EFQ</div>
        <div class="tl-val">{met_badge}</div>
        <div class="tl-sub">rest_g={chk.get("mrest_g", 0):.2f} · rest_s={chk.get("mrest_s", 0):.2f}</div>
      </div>
      <div class="tl-card {"ok" if efi_ok else "bad"}">
        <div class="tl-lbl">EFI bad_* (реестр требований)</div>
        <div class="tl-val">{efi_badge}</div>
        <div class="tl-sub">lost мес.: {len(chk.get("lost") or [])} · max: {esc(str(chk.get("efi_bad_max") or "{}"))}</div>
      </div>
    </div>

    <div class="grid2">
      <div class="card"><h3>«Прочее» мира (w.other) и выкуп уровней</h3><div id="ch_leak_other" class="chart"></div></div>
      <div class="card"><h3>Дрейф движка (eng_gap) vs разрыв рынка ванили (mkt_gap)</h3><div id="ch_leak_gap" class="chart"></div></div>
    </div>
    <div class="grid2">
      <div class="card"><h3>Сверка физической массы металла мира (норма = 0)</h3><div id="ch_mrest" class="chart"></div></div>
      <div class="card"><h3>Скорость прогона (реальных секунд на игровой месяц)</h3><div id="ch_spd" class="chart"></div></div>
    </div>
    <div class="card">
      <h3>Динамический CPU-профиль (10 подсистем ld_sched_* + Топ-15 форка vs Ваниль)</h3>
      <div class="subpills" id="profPills">
        <button type="button" class="active" data-pview="overview">Планировщик (10 подсистем) + Топ-15 форка</button>
        <button type="button" data-pview="callees">Все Inclusive (callees)</button>
        <button type="button" data-pview="callers">Все Exclusive (callers)</button>
        <button type="button" data-pview="by_file">Суммарно по файлам</button>
      </div>
      <div id="profContainer"></div>
    </div>
    <div class="card">
      <h3>Рынки: дрейф движка (Δleak_cum) vs разрыв ордеров ванили (gap_cum)</h3>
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
      <h3>Нагрузка по числу объектов модели (НЕ замер CPU!)</h3>
      <div id="ch_ops" class="chart"></div>
      <div class="tw" style="margin-top:10px"><table><thead><tr><th>Год</th>{"".join(f'<th class="n">{esc(n)}</th>' for _, n in OPS)}</tr></thead><tbody>{ops_rows_html}</tbody></table></div>
      {ops_more}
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
    return html


def render(D, out, base=None, title=None):
    """Render HTML with strict < 4,000,000 byte Paseo budget guard."""
    if D.get('saves'):
        D = dict(D, saves={k: v for k, v in D['saves'].items() if k not in ('save_diff_start_end', 'audit_slices')})
    months_n = len(D['S'].get('t') or [])
    tags_map = D.get('tags') or {}
    cohort = set(D.get('big') or [])
    for c, tg in tags_map.items():
        if tg in QUICK_TAGS:
            cohort.add(c)

    # Level 0: full monthly for <= 150 months; for > 150 months automatically decimate minors to quarterly
    if months_n > 150:
        c0 = {c: (cc if c in cohort else _decimate_country_dict(cc, 3)) for c, cc in D['C'].items()}
        mode0 = 'cohort-monthly+minors-quarterly'
    else:
        c0 = D['C']
        mode0 = 'full'

    strategies = [
        (mode0, c0, D['eff_c'], D['bk_last'], D['co_top']),
        ('no-minor-eff', c0, {c: v for c, v in D['eff_c'].items() if c in cohort}, D['bk_last'], D['co_top']),
        (
            'minors-annual',
            {c: (cc if c in cohort else _decimate_country_dict(cc, 12)) for c, cc in D['C'].items()},
            {c: v for c, v in D['eff_c'].items() if c in cohort},
            {c: v for c, v in D['bk_last'].items() if c in cohort},
            {c: v for c, v in D['co_top'].items() if c in cohort},
        ),
        (
            'cohort-quarterly',
            {c: (_decimate_country_dict(cc, 3) if c in cohort else _decimate_country_dict(cc, 12)) for c, cc in D['C'].items()},
            {},
            {c: v for c, v in D['bk_last'].items() if c in cohort},
            {c: v for c, v in D['co_top'].items() if c in cohort},
        ),
        (
            'cohort-only',
            {c: _decimate_country_dict(cc, 3) for c, cc in D['C'].items() if c in cohort},
            {},
            {c: v for c, v in D['bk_last'].items() if c in cohort},
            {c: v for c, v in D['co_top'].items() if c in cohort},
        ),
    ]

    chosen_html = None
    chosen_mode = mode0
    chosen_bytes = 0
    for mode, c_w, eff_w, bk_w, co_w in strategies:
        html = _build_html_with_payload(D, base, title, c_w, eff_w, bk_w, co_w, mode)
        b_len = len(html.encode('utf-8'))
        chosen_html = html
        chosen_mode = mode
        chosen_bytes = b_len
        if b_len < TARGET_HTML_BYTES:
            break

    if chosen_bytes >= MAX_HTML_BYTES:
        raise RuntimeError(
            f'HTML превышает строгий лимит Paseo {MAX_HTML_BYTES:,} байт даже после автосжатия '
            f'({chosen_bytes:,} байт, режим {chosen_mode})!'
        )

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='') as f:
        f.write(chosen_html)
    return out, chosen_bytes, chosen_mode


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
    series = D['S']
    series['a.real_w'] = [
        round(loan - inflation, 4) if loan is not None and inflation is not None else None
        for loan, inflation in zip(series.get('a.lrate_w', []), series.get('a.infl_w', []))
    ]
    if 'a.vel_w' not in series and series.get('a.gdp') and (series.get('w.m2') or series.get('a.m2')):
        m2s = series.get('w.m2') or series.get('a.m2')
        series['a.vel_w'] = [
            round(g / m, 3) if g is not None and m is not None and m > 0 else None
            for g, m in zip(series.get('a.gdp', []), m2s)
        ]
    D.setdefault('countries', list(D.get('end', {}).keys()))
    D.setdefault('tags', {})
    D.setdefault('fd_last', {})
    D.setdefault('bk_last', {})
    D.setdefault('br_last', [])
    D.setdefault('co_top', {})
    D.setdefault('eff_w', {})
    D.setdefault('eff_c', {})
    D.setdefault('has_eff', False)
    D.setdefault('has_inc_share', False)
    D.setdefault('has_e_to_g', False)
    D.setdefault('crises', [])
    if 'gdp_outlier' not in D:
        D['gdp_outlier'] = gdp_outliers(D['S'], D['C'])
    D['mu_rows'] = latest_mu(D.get('mu_rows') or [])
    D.setdefault('mu_events', [])
    D.setdefault('profile', None)
    D.setdefault('saves', None)
    D.get('chk', {}).setdefault('efi_n', 0)
    D.get('chk', {}).setdefault('efi_bad_n', 0)
    D.get('chk', {}).setdefault('efi_bad_max', {})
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
    saves_arg = opt('--saves')
    audit_jsonl_arg = opt('--audit-jsonl')

    if src:
        D = load_data(src)
        src_dir = os.path.dirname(os.path.abspath(src))
        if profile_arg:
            p_path = find_profile_csv(src_dir, profile_arg)
            if p_path:
                D['profile'] = read_profile_csv(p_path)
        if saves_arg:
            s_path = find_saves_source(src_dir, saves_arg)
            if s_path:
                tag_to_name = {tg: c for c, tg in (D.get('tags') or {}).items()}
                cohort = set(D.get('big') or []) | {tag_to_name[tg] for tg in QUICK_TAGS if tg in tag_to_name}
                D['saves'] = build_saves_model(load_raw_saves(s_path), tag_to_name, cohort)
        out = a[0]
    else:
        run, out = a[0], a[1]
        D = read_run(run, until, profile_arg=profile_arg, saves_arg=saves_arg)
        if data_out:
            save_data(D, data_out)

    B = load_data(base) if base else None
    _, html_bytes, detail_mode = render(D, out, B, title)

    # Always emit compact machine-readable audit_facts.jsonl (next to out.html unless --audit-jsonl given)
    audit_path = audit_jsonl_arg or os.path.join(os.path.dirname(os.path.abspath(out)), 'audit_facts.jsonl')
    write_audit_jsonl(D, audit_path, html_bytes=html_bytes, detail_mode=detail_mode)

    saves_cnt = D['saves']['count'] if D.get('saves') else 0
    print(
        f'{out}: {html_bytes:,} bytes ({detail_mode}) | {D["chk"]["lines"]} lines to {D["chk"]["last"]}; '
        f'countries={len(D["countries"])}, saves={saves_cnt}, eff_new={D["has_eff"]}, '
        f'inc_share={D.get("has_inc_share", False)}, e_to_g={D.get("has_e_to_g", False)}, '
        f'profile={"yes" if D.get("profile") else "no"}, errors={sum(n for _, n in D["err"])} | '
        f'audit={audit_path}'
    )


if __name__ == '__main__':
    main()
