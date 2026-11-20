"""Данные валют форка «E&F: Ledgerdemain» (R1б.2): переменная валюты страны и таблица 95 валют.

    python3 tools/regen_ld_currency_data.py [--check]

Источник — список валют `tools/data/ld_currencies.txt` (`ld_curdata`; законы валют E&F — в архиве форка с R8в, шаг 5),
история E&F `common/history/global/99_ef_history_global_variable.txt` (у кого какая валюта — `var:zz_ef_cur`, стандарт и
паритет на 1836), названия и символы `localization/<язык>/01_ef_currency_name_localization_l_<язык>.yml` (`<cur>`,
`<cur>_texture`).

Пишет:
- `common/scripted_effects/ld_currency_var.txt` — `zz_ef_cur_set`: валюта — данные (`var:zz_ef_cur = flag:<cur>`
  ставят история E&F и союз), нет переменной — валюты E&F нет, слово национальное
  (ADR-0072, С17); по ней — лестницы E&F и модели по валютам и название;
- в `common/customizable_localization/00_ef_localization_ custom.txt` — тело `currency_name` (символ `currency_symbol` —
  `tools/regen_ld_currency_symbol.py`);
- там же `zz_ef_cur_par_update` — у эмитента золото на единицу его денег за границей (`var:zz_ef_rq_gpm`) и размен
  на металл (`var:zz_ef_rq_conv`) для оценки требований (`ld_claims.txt`, ADR-0074, ADR-0075);
- национальные валюты (страна без своей): `zz_ef_cur_set` зовёт `zz_ef_cur_noun_set`, `currency_name` — ветки
  `zz_ef_cur_nat_<слово>` (`tools/regen_ld_currency_national.py`);
- `docs/код/currency-table.md` — таблица: ключ, название (англ., рус.), ISO, страны и паритет на 1836.

ISO — справочник ниже (для исторических валют без кода — «—»). `--check` — только сравнить, код выхода 1 при расхождениях.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ld_curdata  # noqa: E402
import ld_gen  # noqa: E402
from vic3tools.legacy import ld_pdx  # noqa: E402
from regen_ld_currency_national import groups as _national_groups, nouns_used as _national_nouns, LAW_NOUN, NOUNS  # noqa: E402

FORK = ld_gen.FORK
CHECK = ld_gen.CHECK
HIST = "common/history/global/99_ef_history_global_variable.txt"
CUSTOM = "common/customizable_localization/00_ef_localization_ custom.txt"
VAR_FILE = "common/scripted_effects/ld_currency_var.txt"
TABLE = "docs/код/currency-table.md"
NAMES = "localization/{0}/01_ef_currency_name_localization_l_{0}.yml"

ISO = {
    "pound_sterling": "GBP", "franc_french_franc": "FRF", "franc_swiss_franc": "CHF", "franc_belgian_franc": "BEF",
    "franc_luxembourgish_franc": "LUF", "dollar_united_states_dollar": "USD", "dollar_canadian_dollar": "CAD",
    "dollar_australian_dollar": "AUD", "dollar_new_zealand_dollar": "NZD", "dollar_liberian_dollar": "LRD",
    "dollar_sierra_leonean_dollar": "SLL", "gulden_florin": "NLG", "gulden_hungarian_forint": "HUF",
    "gulden_indies_guilder": "—", "krone_danish_krone": "DKK", "krone_swedish_krona": "SEK", "krone_norwegian_krone": "NOK",
    "krone_icelandic_krona": "ISK", "krone_czech_koruna": "CSK", "krone_slovak_koruna": "SKK", "krone_estonian_kroon": "EEK",
    "leon_leu": "ROL", "leon_lev": "BGL", "lira": "ITL", "spe_peseta": "ESP", "spe_ruble": "RUB", "spe_yen": "JPY",
    "spe_yuan": "CNY", "spe_zloti": "PLZ", "spe_lithuanian_litas": "LTL", "spe_baht": "THB", "spe_korean_won": "KRW",
    "dinar_serbian_dinar": "RSD", "dinar_yugoslav_dinar": "YUD", "dinar_algerian_dinar": "DZD", "dinar_iraqi_dinar": "IQD",
    "dinar_libyan_dinar": "LYD", "dinar_moroccan_dirham": "MAD", "dinar_omanian_rial": "OMR", "dinar_saudi_riyal": "SAR",
    "dinar_tunisian_dinar": "TND", "dinar_qiran": "IRR", "eco_ethiopian_birr": "ETB", "eco_south_african_rand": "ZAR",
    "eco_nigerian_naira": "NGN", "eco_ghanaian_pound": "GHS", "eco_ariary": "MGA", "eco_west_african_eco": "XOF",
    "eco_central_african_eco": "XAF", "pound_egyptian_pound": "EGP", "peso_mexican_peso": "MXN", "peso": "—",
    "peso_argentine_peso": "ARS", "peso_chilean_peso": "CLP", "peso_colombian_peso": "COP", "peso_philippine_peso": "PHP",
    "peso_venezuelan_peso": "VEB", "peso_guatemalan_quetzal": "GTQ", "real_brazilian_real": "BRL", "rupee_indian_rupee": "INR",
    "lira_ottoman_lira": "TRL",
}


def read(rel):
    return ld_pdx.read(os.path.join(FORK, rel))


def currencies():
    return ld_curdata.currencies()


def history():
    """{cur: [(tag, standard, parity)]} -- the start's currency laws in E&F's history."""
    src, _, _ = read(HIST)
    out = {}
    for m in re.finditer(r"c:([A-Z0-9]{3}) \?= this\s*\}(.*?)(?=\n\t\tif = \{|\Z)", src, re.S):
        tag, body = m.group(1), m.group(2)
        cur = re.search(r"name = zz_ef_cur value = flag:([a-z_]+)\b", body)
        if not cur:
            continue
        std = re.search(r"activate_law = law_type:law_([a-z]+)_standard\b", body)
        par = re.search(r"name = money_value_target_1\s*value = ([0-9.]+)", body)
        out.setdefault(cur.group(1), []).append((tag, std.group(1) if std else "", par.group(1) if par else ""))
    return out


def names(lang):
    src, _, _ = read(NAMES.format(lang))
    return dict(re.findall(r'^\s+([a-z_]+):\d*\s+"(.*)"', src, re.M))


_changed = []


def put_file(rel, text):
    dst = os.path.join(FORK, rel)
    old = ld_pdx.read(dst)[0] if os.path.exists(dst) else None
    if old is not None and old.replace("\r\n", "\n").lstrip("﻿") == text:
        return
    _changed.append(rel)
    if not CHECK:
        ld_pdx.write(dst, text, bom=rel.endswith(".txt"), eol="\n")


def var_text(curs):
    L = ["﻿# GENERATED by tools/regen_ld_currency_data.py (vic3_mods) -- do not edit by hand.",
         "# the country's currency as data -- var:zz_ef_cur = flag:<cur>, set by E&F's history and a currency union",
         "# (ld_monetary_union.txt); no var -- no E&F currency, a national word (ADR-0072, С17; E&F's currency laws --",
         "# _archive/ef_currency_laws/, R8в). Called at the start (ld_start_setup.txt),",
         "# a new country's init, every January (zz_ef_money_model_monthly_step), after an introduction; read by E&F's and",
         "# the model's per-currency ladders and currency_name / currency_symbol. Table: docs/код/currency-table.md.",
         "zz_ef_cur_set = {"]
    # R3а (8.10): no currency of its own -- a national one by the capital's region (ld_currency_national.txt)
    L.append("\tzz_ef_cur_names = yes")
    L.append("\tif = { limit = { zz_ef_logs_on = yes } debug_log = \"EFM|[TimeKeeper.GetCurrentDate.GetString]|"
             "[THIS.GetCountry.GetNameNoFormatting]|cur_nat|[THIS.GetCountry.GetCustom('currency_name')]|code [THIS.GetCountry.GetCustom('currency_code')]|sign [THIS.GetCountry.GetCustom('currency_symbol')]\" }")
    L.append("\tzz_ef_cur_par_update = yes")
    L.append("}")
    L += ["",
          "# The currency's name: its word. Every country at the game's load (on_game_started_after_lobby,",
          "# on_actions/ld_currency_name_on_actions.txt), then with zz_ef_cur_set.",
          "zz_ef_cur_names = {",
          "\tif = { limit = { NOT = { has_variable = zz_ef_cur } } zz_ef_cur_noun_set = yes }",
          "\telse = { zz_ef_cur_name_set = yes }",
          "}"]
    L += ["",
          "# The user: every currency is named «<the country's adjective> <word>» -- «Russian ruble, British pound»;",
          "# the issuer of a country's currency is the country itself (Upper Canada on the pound -- «Upper Canadian pound»).",
          "# The word of an E&F currency (var:zz_ef_cur_noun; a national one -- zz_ef_cur_noun_set, ld_currency_national.txt).",
          "zz_ef_cur_name_set = {"]
    first = True
    for c in curs:
        if c not in LAW_NOUN:
            continue
        L.append(f"\t{'if' if first else 'else_if'} = {{ limit = {{ var:zz_ef_cur ?= flag:{c} }} "
                 f"set_variable = {{ name = zz_ef_cur_noun value = flag:{LAW_NOUN[c]} }} }}")
        first = False
    # spe_uni (E&F's «Uni», no one at the start) has no word of its own -- the national one
    L.append("\telse = { zz_ef_cur_noun_set = yes }")
    L.append("}")
    L += ["",
          "# The issuer's gold a unit of its money held abroad (var:zz_ef_rq_gpm -- its value against the parity,",
          "# zz_ef_value_to_parity, ADR-0074) and whether it counts in an exchange standard's cover (var:zz_ef_rq_conv -- the",
          "# issuer redeems in metal, zz_ef_convertible_v, ADR-0075): the register of claims values the holdings by them",
          "# (scripted_effects/ld_claims.txt). Monthly (zz_ef_money_model_monthly_step) and with zz_ef_cur_set; last month's, so",
          "# two issuers holding each other's money do not read each other in a loop.",
          "zz_ef_cur_par_update = {",
          "\tif = {",
          "\t\tlimit = { zz_ef_nr_issuer = yes }",
          "\t\tset_variable = { name = zz_ef_rq_gpm value = zz_ef_value_to_parity }",
          "\t\tset_variable = { name = zz_ef_rq_conv value = zz_ef_convertible_v }",
          "\t}",
          "}"]
    return "\n".join(L) + "\n"


def custom_text(curs):
    def one(key, suffix):
        L = [f"{key} = {{", "\ttype = country", "\tlog_loc_errors = no", "",
             "\t# the country's currency from var:zz_ef_cur (scripted_effects/ld_currency_var.txt); was 95 checks of",
             "\t# E&F's currency by culture per call", "\t#generic", "\ttext = {",
             "\t\ttrigger = { NOT = { has_variable = zz_ef_cur } NOT = { has_variable = zz_ef_cur_noun } }",
             f"\t\tlocalization_key = spe_uni{suffix}", "\t}"]
        if key == "currency_name":
            # the user (8.10): no defaults -- every country has its word from the game's load
            # (zz_ef_cur_names, on_actions/ld_currency_name_on_actions.txt)
            del L[-5:]
            # ADR-0072: no monetary system -- no currency of its own: metal by weight (the name comes with a standard)
            L += ["\t#no monetary system", "\ttext = {",
                  "\t\ttrigger = { has_law = law_type:law_no_monetary_system }",
                  "\t\tlocalization_key = zz_ef_cur_none", "\t}"]
            # the user (8.10): every currency -- «<the country's adjective> <word>» (tools/regen_ld_currency_national.py)
            for n in _national_nouns(_national_groups()):
                L += [f"\t#{n}", "\ttext = {",
                      f"\t\ttrigger = {{ var:zz_ef_cur_noun ?= flag:{n} }}",
                      f"\t\tlocalization_key = zz_ef_cur_nat_{n}", "\t}"]
        else:
            L += ["\ttext = {", "\t\ttrigger = { NOT = { has_variable = zz_ef_cur } has_variable = zz_ef_cur_noun }",
                  f"\t\tlocalization_key = spe_uni{suffix}", "\t}"]
        for c in (curs if key != "currency_name" else []):
            L += [f"\t#{c}", "\ttext = {", f"\t\ttrigger = {{ var:zz_ef_cur ?= flag:{c} }}",
                  f"\t\tlocalization_key = {c}{suffix}", "\t}"]
        L.append("}")
        return "\n".join(L)
    return one("currency_name", "") + "\n"


def table_text(curs, hist, en, ru):
    L = ["---", "type: reference",
         'description: "Таблица валют форка: ключ, название (англ., рус.), ISO, страны и паритет на 1836 — генерат"',
         "project: vic3", "tags: [форк, код]", 'generated: "tools/regen_ld_currency_data.py"', "---",
         "# Таблица валют", "",
         "Сгенерирована `tools/regen_ld_currency_data.py` из законов, истории и локализации форка — руками не",
         "править. Переменная валюты страны — `var:zz_ef_cur` (`flag:<ключ>`), `docs/код/currencies.md`. Паритет — металл на",
         "национальную единицу из истории E&F на 1.1.1836 (курс между валютами и подписи; в деньгах движка не участвует, ADR-0039).",
         "Название в игре — «<прилагательное страны> <слово>» (эмитент — сама страна; `currency_name`); столбцы «название» —",
         "названия E&F по ключу (окна E&F).",
         "Код в игре — две буквы страны + первая буква слова (`GBP`, `CHF`; `currency_code`), в окнах — знак у выбранных кодов,",
         "у остальных код (`currency_symbol`, `tools/regen_ld_currency_symbol.py`, ADR-0155). Столбец ISO — справочный.",
         "", "| ключ | слово в игре | название E&F | по-русски E&F | ISO | страны 1836: стандарт, паритет |",
         "| --- | --- | --- | --- | --- | --- |"]
    for c in curs:
        h = "; ".join(f"{t}: {s or '—'}, {p or '—'}" for t, s, p in hist.get(c, [])) or "—"
        w = f"{NOUNS[LAW_NOUN[c]][1]} / {NOUNS[LAW_NOUN[c]][0]}" if c in LAW_NOUN else "национальное"
        L.append(f"| `{c}` | {w} | {en.get(c, '—')} | {ru.get(c, '—')} | {ISO.get(c, '—')} | {h} |")
    return "\n".join(L) + "\n"


def main():
    curs = currencies()
    if len(curs) != 95:
        raise SystemExit(f"{len(curs)} currencies, expected 95")
    put_file(VAR_FILE, var_text(curs).lstrip("﻿"))
    ld_gen.emit(CUSTOM, custom_text(curs))
    put_file(TABLE, table_text(curs, history(), names("english"), names("russian")))
    ld_gen.report("regen_ld_currency_data")
    for x in _changed:
        print(f"  {'differs' if CHECK else 'written'}: {x}")
    if CHECK and (_changed or ld_gen._stats["changed"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
