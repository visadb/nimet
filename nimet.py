#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import csv
import json
import os
import re
import subprocess
import urllib.parse

def read_names(filename):
    with open(filename) as f:
        namedata = csv.reader(f, delimiter=";")
        next(namedata)  # ignore header
        return {line[0]: int(line[1].replace(u"\U000000A0", "")) for line in namedata}


naisten_ekat = read_names("etunimitilasto-2023-02-03-dvv/Naiset ens-Table 1.csv")
miesten_nimet = read_names("etunimitilasto-2023-02-03-dvv/Miehet kaikki-Table 1.csv")

nimet = {nimi: (naiset, nimi in miesten_nimet and miesten_nimet[nimi] or 0) for nimi, naiset in naisten_ekat.items()}

konsonantit = "bcdfghjklmnpqrstvwxz"

erikseen_sallitut = set([
    "Papu",
])

with open("poissuljetut.txt") as f:
    poissuljetut = set([nimi.strip() for nimi in f.readlines() if nimi.strip()])

def kielletyt_osat(n, osat):
    return [o for o in osat if o in n.lower()]

# Jokainen suodin palauttaa syyn merkkijonona, jos se osuu nimeen, ja muuten None.
sallivat_suotimet = [
    lambda n, _: "erikseen sallittu" if n in erikseen_sallitut else None,
]

poissulkevat_suotimet = [
    lambda n, y: f"liian harvinainen ({y[0]} < 20)" if y[0] < 20 else None,
    lambda n, y: f"liian suosittu ({y[0]} >= 7200)" if y[0] >= 7200 else None,
    lambda n, y: f"miehiä paljon enemmän kuin naisia ({y[1]} > 3 * {y[0]})" if y[1] > 3 * y[0] else None,
    lambda n, _: f"liian lyhyt ({len(n)} < 3)" if len(n) < 3 else None,
    lambda n, _: f"liian pitkä ({len(n)} > 6)" if len(n) > 6 else None,
    lambda n, _: f"päättyy konsonanttiin ({n[-1]})" if n[-1] in konsonantit else None,
    lambda n, _: "päättyy ie" if n.lower().endswith("ie") else None,
    lambda n, _: (k := kielletyt_osat(n, "bcdéfgqrwxzyöäå")) and f"kielletty kirjain ({', '.join(k)})" or None,
    lambda n, _: (k := kielletyt_osat(n, ["ii", "kk", "ll", "pp", "sh", "tt"])) and f"kielletty kirjainyhdistelmä ({', '.join(k)})" or None,
    lambda n, _: "poissuljettu (poissuljetut.txt)" if n in poissuljetut else None,
]

def tee_paatos(nimi, yleisyys):
    """Palauttaa (mukana, syyt), missä syyt sisältää kaikki nimeen osuneet sallivat ja poissulkevat suotimet."""
    sallivat_syyt = [syy for f in sallivat_suotimet if (syy := f(nimi, yleisyys))]
    poissulkevat_syyt = [syy for f in poissulkevat_suotimet if (syy := f(nimi, yleisyys))]
    mukana = bool(sallivat_syyt) or not poissulkevat_syyt
    syyt = sallivat_syyt + poissulkevat_syyt or ["ei poissulkevia syitä"]
    return mukana, syyt

paatokset = {nimi: tee_paatos(nimi, yleisyys) for nimi, yleisyys in nimet.items()}

with open("päätökset.csv", "w", newline="") as f:
    kirjoittaja = csv.writer(f)
    kirjoittaja.writerow(["nimi", "mukana", "syyt"])
    for nimi, (mukana, syyt) in sorted(paatokset.items()):
        kirjoittaja.writerow([nimi, mukana, "; ".join(syyt)])

filtered = {nimi: yleisyys for nimi, yleisyys in nimet.items() if paatokset[nimi][0]}

def tuple_sum(tuples):
    return tuple(sum(zipped) for zipped in zip(*tuples))
def nimipalveluyleisyyden_minimi_ja_maksimi(nimipalveluyleisyys):
    if nimipalveluyleisyys == "alle 5":
        return 1, 4
    else:
        return int(nimipalveluyleisyys), int(nimipalveluyleisyys)

def muotoile_vaihteluvali(minimi, maksimi):
    if minimi == maksimi:
        return str(minimi)
    else:
        return f"{minimi}-{maksimi}"
def laske_nimen_yleisyys_alkaen_2010(nimipalvelu_data):
    if nimipalvelu_data is None:
        return "?", "?"
    miehet_min, miehet_max = tuple_sum([nimipalveluyleisyyden_minimi_ja_maksimi(d) for d in [nimipalvelu_data[0], nimipalvelu_data[2]]])
    naiset_min, naiset_max = tuple_sum([nimipalveluyleisyyden_minimi_ja_maksimi(d) for d in [nimipalvelu_data[1], nimipalvelu_data[3]]])
    return muotoile_vaihteluvali(naiset_min, naiset_max), muotoile_vaihteluvali(miehet_min, miehet_max)

def muotoile_nimipalvelun_lukumaara(lukumaara):
    return "alle 5" if int(lukumaara) < 0 else lukumaara  # nimipalvelu esittää alle viiden lukumäärät negatiivisina

def hae_nimen_yleisyysdata_nimipalvelusta(nimi):
    """Palauttaa nimen lukumäärät vuosikymmenittäin muodossa {alkuvuosi: (miehiä, naisia)} tai None jos haku epäonnistui."""
    url = "https://nimipalvelu.dvv.fi/etunimihaku?nimi=" + urllib.parse.quote(nimi)
    html = subprocess.run(["curl", "-s", url], capture_output=True, text=True).stdout
    # Next.js upottaa hakutuloksen sivuun self.__next_f.push-kutsuina, joiden sisältä löytyy kuvaajan data
    payload = "".join(json.loads('"' + osa + '"') for osa in re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html))
    vuosikymmenet = re.findall(r'\{"years":\{"type":"string","value":"(\d{4})–\d{4}"\},"men":\{"type":"numeric","values":\[(-?\d+)\]\},"women":\{"type":"numeric","values":\[(-?\d+)\]\}', payload)
    if not vuosikymmenet:
        return None
    return {int(alkuvuosi): (muotoile_nimipalvelun_lukumaara(miehet), muotoile_nimipalvelun_lukumaara(naiset)) for alkuvuosi, miehet, naiset in vuosikymmenet}

def hae_nimen_yleisyysdata_alkaen_2010_nimipalvelusta(nimi):
    cache_file_path = f"nimipalvelu_cache/{nimi}"
    if os.path.isfile(cache_file_path) and os.path.getsize(cache_file_path) > 0:
        with open(cache_file_path) as f:
            return [l for l in f.read().split("\n") if l]
    else:
        vuosikymmenet = hae_nimen_yleisyysdata_nimipalvelusta(nimi)
        if vuosikymmenet is None:
            return None  # haku epäonnistui (esim. ei verkkoa tai tuntematon nimi), ei tallenneta välimuistiin
        miehet_2010, naiset_2010 = vuosikymmenet.get(2010, ("0", "0"))
        miehet_2020, naiset_2020 = vuosikymmenet.get(2020, ("0", "0"))
        with open(cache_file_path, "w") as f:
            f.write("\n".join([miehet_2010, naiset_2010, miehet_2020, naiset_2020]) + "\n")
        return hae_nimen_yleisyysdata_alkaen_2010_nimipalvelusta(nimi)

header = f"{'Nimi':6} {'Naisia':6} {'Miehiä':6} {'Naisia 2010-':>12} {'Miehiä 2010-':>12}"
print(header)
print("-" * len(header))
for nimi, (n, m) in sorted(filtered.items()):
    naisia_alkaen_2010, miehia_alkaen_2010 = laske_nimen_yleisyys_alkaen_2010(hae_nimen_yleisyysdata_alkaen_2010_nimipalvelusta(nimi))
    print(f"{nimi:6} {n:6} {m:6} {naisia_alkaen_2010:>12} {miehia_alkaen_2010:>12}")
print(f"Yhteensä {len(filtered)} nimeä")
