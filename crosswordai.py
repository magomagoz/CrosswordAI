import html as html_lib
import re
import unicodedata
import requests
import streamlit as st
from fpdf import FPDF
import json

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None


class EstrattoreDefinizioniWeb:
    """
    Recupera definizioni da Dizy, Treccani, Wiktionary IT e Wikipedia IT,
    le adatta a stile cruciverba e rimuove la parola soluzione dalla definizione.
    """
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
        ),
        "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
    }

    MARKER_ERRORE = (
        "definizione non disponibile",
        "definizione non trovata",
        "errore",
    )

    URL_DIZIONARIO_IT = "https://raw.githubusercontent.com/napolux/paroleitaliane/master/parole_italiane.txt"

    @classmethod
    def carica_dizionario_ortografico(cls, cache_lessico):
        if cache_lessico.get("caricato"):
            return cache_lessico["parole"]
        try:
            res = requests.get(cls.URL_DIZIONARIO_IT, headers=cls.HEADERS, timeout=6)
            if res.status_code == 200:
                parole = {
                    riga.strip().upper()
                    for riga in res.text.splitlines()
                    if riga.strip().isalpha()
                }
                cache_lessico["parole"] = parole
                cache_lessico["caricato"] = True
                return parole
        except Exception:
            pass
        cache_lessico["parole"] = set()
        cache_lessico["caricato"] = False
        return set()

    @classmethod
    def verifica_esistenza_parola(cls, parola, cache_lessico, cache_definizioni):
        p = (parola or "").strip().upper()
        if not p or not p.isalpha():
            return False, "Contiene caratteri non validi"

        lessico = cls.carica_dizionario_ortografico(cache_lessico)
        if lessico and p in lessico:
            return True, "Parola verificata nel vocabolario italiano"

        # Fallback online (utile per sigle, nomi propri, numeri romani o voci enciclopediche)
        defn = cls.ottieni_definizione(p, cache_definizioni)
        ok_def, _ = cls._valida_definizione(defn)
        if ok_def:
            return True, "Trovata nelle fonti enciclopediche online"

        return False, "Parola inesistente o scritta in modo errato"

    @classmethod
    def _cerca_google_api(cls, parola):
        try:
            import os
            import streamlit as st
            api_key = st.secrets.get("GOOGLE_API_KEY") if hasattr(st, "secrets") else None
            cx = st.secrets.get("GOOGLE_CX") if hasattr(st, "secrets") else None
            api_key = api_key or os.getenv("GOOGLE_API_KEY")
            cx = cx or os.getenv("GOOGLE_CX")
            if not api_key or not cx:
                return None

            res = requests.get(
                "https://www.googleapis.com/customsearch/v1",
                params={"key": api_key, "cx": cx, "q": f"{parola} significato definizione", "hl": "it"},
                headers=cls.HEADERS,
                timeout=6,
            )
            if res.status_code != 200:
                return None
            items = res.json().get("items") or []
            if not items:
                return None
            for item in items:
                snippet = cls._sintetizza_definizione(parola, item.get("snippet", ""))
                if snippet:
                    return snippet
            return f"Voce riscontrata tramite ricerca web ({len(parola)} lettere)"
        except Exception:
            return None

    @classmethod
    def _cerca_web_generica(cls, parola):
        def_google = cls._cerca_google_api(parola)
        if def_google:
            return def_google

        try:
            res = requests.get(
                "https://html.duckduckgo.com/html/",
                params={"q": f"{parola} definizione significato"},
                headers=cls.HEADERS,
                timeout=6,
            )
            if res.status_code != 200 or not res.text:
                return None
            snippets = re.findall(
                r'class=["\']result__snippet[^>]*>(.*?)</(?:a|div)>',
                res.text,
                flags=re.IGNORECASE | re.DOTALL,
            )
            for raw_snip in snippets:
                sintesi = cls._sintetizza_definizione(parola, raw_snip)
                if sintesi and len(sintesi) >= 8:
                    return sintesi
        except Exception:
            return None
        return None
        
    @classmethod
    def _pulisci_testo(cls, testo):
        if not testo:
            return ""
        testo = html_lib.unescape(str(testo))
        testo = re.sub(r"<[^>]+>", " ", testo)
        testo = re.sub(r"\s+", " ", testo).strip()
        return testo

    @classmethod
    def _slug_vocabolo(cls, parola):
        norm = unicodedata.normalize("NFKD", parola.lower().strip())
        senza_accenti = "".join(ch for ch in norm if not unicodedata.combining(ch))
        return re.sub(r"[^a-z0-9-]", "", senza_accenti)

    @classmethod
    def _maschera_soluzione(cls, definizione, parola):
        p = (parola or "").strip()
        if not p or not definizione:
            return definizione
        pattern = re.compile(rf"\b{re.escape(p)}[a-zàèéìòù]*\b", flags=re.IGNORECASE)
        mascherata = pattern.sub("...", definizione)
        mascherata = re.sub(r"(\.\.\.\s*)+", "... ", mascherata)
        return re.sub(r"\s+", " ", mascherata).strip()

    @classmethod
    def _sintetizza_definizione(cls, parola, testo_grezzo):
        pulito = cls._pulisci_testo(testo_grezzo)
        if not pulito:
            return f"Definizione non trovata online per {parola}"

        frasi = re.split(r"(?<=[.!?;])\s+", pulito)
        prima = frasi[0].strip() if frasi else pulito
        prima = re.sub(r"^\s*[-•*]+\s*", "", prima)
        prima = re.sub(
            rf"^{re.escape(parola)}\s*(\([^)]*\))?\s*[:\-–—]\s*",
            "",
            prima,
            flags=re.IGNORECASE
        ).strip()

        prima = cls._maschera_soluzione(prima, parola)
        prima = prima.rstrip(". ").strip()

        if len(prima) > 135:
            troncata = prima[:132].rsplit(" ", 1)[0].rstrip(",;:")
            prima = f"{troncata}..."

        if prima:
            prima = prima[0].upper() + prima[1:]
            return prima
        return f"Voce di {len(parola)} lettere da definire"

    @classmethod
    def _estrai_testo_html(cls, html_raw, selettori):
        if not html_raw:
            return None
        if BeautifulSoup is not None:
            soup = BeautifulSoup(html_raw, "html.parser")
            for tag in soup(["script", "style", "nav", "header", "footer"]):
                tag.decompose()
            for sel in selettori:
                el = soup.select_one(sel)
                if el:
                    txt = cls._pulisci_testo(el.get_text(" ", strip=True))
                    if len(txt) >= 8:
                        return txt
        else:
            for pattern in selettori:
                match = re.search(pattern, html_raw, flags=re.IGNORECASE | re.DOTALL)
                if match:
                    txt = cls._pulisci_testo(match.group(1))
                    if len(txt) >= 8:
                        return txt
        return None

    @classmethod
    def _cerca_dizy(cls, parola):
        slug = cls._slug_vocabolo(parola)
        if not slug:
            return None
        url = f"https://www.dizy.com/it/voce/{slug}"
        try:
            res = requests.get(url, headers=cls.HEADERS, timeout=6)
            if res.status_code != 200:
                return None
            grezzo = cls._estrai_testo_html(
                res.text,
                [
                    "meta[name='description']",
                    ".definizione",
                    ".significato",
                    "article p",
                ]
            )
            if BeautifulSoup is not None and not grezzo:
                soup = BeautifulSoup(res.text, "html.parser")
                meta = soup.find("meta", attrs={"name": "description"})
                if meta and meta.get("content"):
                    grezzo = cls._pulisci_testo(meta["content"])
            if grezzo and "404" not in grezzo.lower():
                return cls._sintetizza_definizione(parola, grezzo)
        except Exception:
            return None
        return None

    @classmethod
    def _cerca_treccani(cls, parola):
        slug = cls._slug_vocabolo(parola)
        if not slug:
            return None
        url = f"https://www.treccani.it/vocabolario/{slug}/"
        try:
            res = requests.get(url, headers=cls.HEADERS, timeout=6)
            if res.status_code != 200:
                return None
            grezzo = cls._estrai_testo_html(
                res.text,
                [
                    "meta[name='description']",
                    ".definition",
                    ".lemma-text",
                    "article p",
                ]
            )
            if BeautifulSoup is not None and not grezzo:
                soup = BeautifulSoup(res.text, "html.parser")
                meta = soup.find("meta", attrs={"name": "description"})
                if meta and meta.get("content"):
                    grezzo = cls._pulisci_testo(meta["content"])
            if grezzo and len(grezzo) >= 8:
                return cls._sintetizza_definizione(parola, grezzo)
        except Exception:
            return None
        return None

    @classmethod
    def _cerca_wiktionary_api(cls, parola):
        termine = (parola or "").lower().strip()
        if not termine:
            return None
        url = "https://it.wiktionary.org/w/api.php"
        params = {
            "action": "query",
            "prop": "extracts",
            "explaintext": 1,
            "exsectionformat": "plain",
            "format": "json",
            "titles": termine,
        }
        try:
            res = requests.get(url, params=params, headers=cls.HEADERS, timeout=6)
            if res.status_code != 200:
                return None
            pages = res.json().get("query", {}).get("pages", {})
            for page in pages.values():
                if not isinstance(page, dict) or "missing" in page:
                    continue
                estratto = cls._pulisci_testo(page.get("extract", ""))
                if not estratto:
                    continue
                for riga in estratto.split("\n"):
                    riga_pulita = riga.strip(" -•*\t")
                    if len(riga_pulita) >= 10 and not riga_pulita.lower().startswith(
                        ("italiano", "etimologia", "pronuncia", "sinonimi", "traduzioni", "riferimenti")
                    ):
                        sintesi = cls._sintetizza_definizione(parola, riga_pulita)
                        if sintesi:
                            return sintesi
        except Exception:
            return None
        return None

    @classmethod
    def _cerca_wikipedia(cls, parola):
        termine = parola.capitalize().strip()
        url = f"https://it.wikipedia.org/api/rest_v1/page/summary/{termine}"
        try:
            res = requests.get(url, headers=cls.HEADERS, timeout=5)
            if res.status_code != 200:
                return None
            dati = res.json()
            estratto = cls._pulisci_testo(dati.get("extract", ""))
            if estratto and "puo riferirsi a:" not in estratto.lower() and "può riferirsi a:" not in estratto.lower():
                return cls._sintetizza_definizione(parola, estratto)
        except Exception:
            return None
        return None
    
    @classmethod
    def ottieni_definizione(cls, parola, cache):
        p = (parola or "").upper().strip()
        if not p:
            return ""
        if p in cache and not any(m in cache[p].lower() for m in cls.MARKER_ERRORE):
            return cache[p]

        ricerche = (
            "_cerca_wiktionary_api",
            "_cerca_wiktionary_rest",
            "_cerca_wikipedia",
            "_cerca_web_generica",
            "_cerca_dizy",
            "_cerca_treccani",
        )

        definizione = None
        for nome_metodo in ricerche:
            fn = getattr(cls, nome_metodo, None)
            if callable(fn):
                try:
                    risultato = fn(p)
                except Exception:
                    risultato = None
                if risultato and not any(m in str(risultato).lower() for m in cls.MARKER_ERRORE):
                    definizione = risultato
                    break

        if not definizione:
            definizione = f"Definizione non disponibile online per {p}"

        cache[p] = definizione
        return definizione

    @classmethod
    def ottieni_definizione(cls, parola, cache):
        p = parola.upper().strip()
        if not p:
            return ""
        if p in cache and not any(m in cache[p].lower() for m in cls.MARKER_ERRORE):
            return cache[p]

        definizione = (
            cls._cerca_wiktionary_api(p)
            or cls._cerca_wiktionary_rest(p)
            or cls._cerca_wikipedia(p)
            or cls._cerca_web_generica(p)
            or cls._cerca_dizy(p)
            or cls._cerca_treccani(p)
            or f"Definizione non disponibile online per {p}"
        )

        cache[p] = definizione
        return definizione

    @classmethod
    def verifica_esistenza_parola(cls, parola, cache_lessico, cache_definizioni):
        p = (parola or "").strip().upper()
        if not p or not p.isalpha():
            return False, "Contiene caratteri non validi"

        lessico = cls.carica_dizionario_ortografico(cache_lessico)
        if lessico and p in lessico:
            return True, "Parola verificata nel dizionario"

        defn = cls.ottieni_definizione(p, cache_definizioni)
        ok_def, _ = cls._valida_definizione(defn)
        if ok_def:
            return True, "Parola trovata sul web"

        return False, "Parola non trovata sul web"

    @classmethod
    def _valida_definizione(cls, definizione):
        testo = (definizione or "").strip()
        if not testo:
            return False, "Definizione assente o vuota"
        if len(testo) < 5:
            return False, "Definizione troppo breve o incompleta"
        low = testo.lower()
        if any(m in low for m in cls.MARKER_ERRORE):
            return False, testo
        return True, "OK"

    @classmethod
    def verifica_definizioni(cls, stato, cache_definizioni, cache_lessico):
        orizz_raw, vert_raw = MotoreArchitetto.estrai_parole_da_griglia(stato)
        voci = [("Orizzontale", item) for item in orizz_raw] + [("Verticale", item) for item in vert_raw]

        valide = []
        problemi = []

        for direzione, item in voci:
            parola_esiste, motivo_parola = cls.verifica_esistenza_parola(
                item["p"], cache_lessico, cache_definizioni
            )
            defn = cls.ottieni_definizione(item["p"], cache_definizioni)
            ok_def, motivo_def = cls._valida_definizione(defn)

            record = {
                "direzione": direzione,
                "num": item.get("num"),
                "r": item["r"],
                "c": item["c"],
                "p": item["p"],
                "definizione": defn,
                "motivo": motivo_parola if not parola_esiste else motivo_def,
            }

            if parola_esiste and ok_def:
                valide.append(record)
            else:
                problemi.append(record)

        totale = len(valide) + len(problemi)
        return {
            "totale": totale,
            "valide": valide,
            "problemi": problemi,
            "tutto_ok": totale > 0 and len(problemi) == 0,
        }
        
class MotoreArchitetto:
    """
    Classe con metodi statici per gestire lo stato puro (Dizionario)
    evitando i bug di caching di Streamlit.
    """
    @staticmethod
    def inizializza_stato(rows, cols):
        return {
            'rows': rows,
            'cols': cols,
            'griglia': [[' ' for _ in range(cols)] for _ in range(rows)],
            'parole_usate': [],
            'storico_undo': [],
            'storico_redo': []
        }

    @staticmethod
    def salva_stato(stato):
        copia_griglia = [r[:] for r in stato['griglia']]
        copia_parole = list(stato['parole_usate'])
        stato['storico_undo'].append({'griglia': copia_griglia, 'parole_usate': copia_parole})
        stato['storico_redo'] = []

    @staticmethod
    def annulla(stato):
        if stato['storico_undo']:
            copia_griglia = [r[:] for r in stato['griglia']]
            copia_parole = list(stato['parole_usate'])
            stato['storico_redo'].append({'griglia': copia_griglia, 'parole_usate': copia_parole})

            ultimo = stato['storico_undo'].pop()
            stato['griglia'] = ultimo['griglia']
            stato['parole_usate'] = ultimo['parole_usate']
            return True
        return False

    @staticmethod
    def ripristina(stato):
        if stato['storico_redo']:
            copia_griglia = [r[:] for r in stato['griglia']]
            copia_parole = list(stato['parole_usate'])
            stato['storico_undo'].append({'griglia': copia_griglia, 'parole_usate': copia_parole})

            prossimo = stato['storico_redo'].pop()
            stato['griglia'] = prossimo['griglia']
            stato['parole_usate'] = prossimo['parole_usate']
            return True
        return False

    @staticmethod
    def inserisci_parola(stato, parola, r, c, orient):
        MotoreArchitetto.salva_stato(stato)
        p = parola.upper()

        if not any(item['p'] == p and item['r'] == r+1 and item['c'] == c+1 for item in stato['parole_usate']):
            stato['parole_usate'].append({'p': p, 'o': orient, 'r': r+1, 'c': c+1})

        for i in range(len(p)):
            rr, cc = (r+i, c) if orient == 'V' else (r, c+i)
            if 0 <= rr < stato['rows'] and 0 <= cc < stato['cols']:
                stato['griglia'][rr][cc] = p[i]

    @staticmethod
    def toggle_nera(stato, r, c):
        MotoreArchitetto.salva_stato(stato)
        stato['griglia'][r][c] = '#' if stato['griglia'][r][c] != '#' else ' '

    @staticmethod
    def elimina_parola(stato, parola_da_eliminare):
        p = (parola_da_eliminare or "").strip().upper()
        if not p:
            return False

        MotoreArchitetto.salva_stato(stato)
        nuova_lista = [
            item for item in stato['parole_usate']
            if str(item.get('p', '')).strip().upper() != p
        ]

        trovata_in_lista = len(nuova_lista) != len(stato['parole_usate'])
        stato['parole_usate'] = nuova_lista

        # Ricostruisce le lettere delle parole rimaste mantenendo le caselle nere '#'
        for r in range(stato['rows']):
            for c in range(stato['cols']):
                if stato['griglia'][r][c] != '#':
                    stato['griglia'][r][c] = ' '

        for item in stato['parole_usate']:
            p_curr = str(item['p']).strip().upper()
            orient = item['o']
            r_curr = int(item['r']) - 1
            c_curr = int(item['c']) - 1
            for i in range(len(p_curr)):
                rr, cc = (r_curr + i, c_curr) if orient == 'V' else (r_curr, c_curr + i)
                if 0 <= rr < stato['rows'] and 0 <= cc < stato['cols'] and stato['griglia'][rr][cc] != '#':
                    stato['griglia'][rr][cc] = p_curr[i]

        # Se la parola non era tracciata in parole_usate, prova a rimuoverla se presente in griglia
        if not trovata_in_lista:
            rimossa_da_griglia = False
            rows, cols = stato['rows'], stato['cols']
            grid = stato['griglia']

            # Controllo orizzontale
            for r in range(rows):
                riga_str = "".join(grid[r][c] if grid[r][c].isalpha() else " " for c in range(cols))
                idx = riga_str.find(p)
                while idx != -1:
                    for k in range(len(p)):
                        if grid[r][idx + k] != '#':
                            grid[r][idx + k] = ' '
                    rimossa_da_griglia = True
                    idx = riga_str.find(p, idx + 1)

            # Controllo verticale
            for c in range(cols):
                col_str = "".join(grid[r][c] if grid[r][c].isalpha() else " " for r in range(rows))
                idx = col_str.find(p)
                while idx != -1:
                    for k in range(len(p)):
                        if grid[idx + k][c] != '#':
                            grid[idx + k][c] = ' '
                    rimossa_da_griglia = True
                    idx = col_str.find(p, idx + 1)

            if not rimossa_da_griglia:
                stato['storico_undo'].pop()
                return False

        return True

    @staticmethod
    def trova_incastri(stato, parola):
        validi = []
        L = len(parola)
        p_upper = parola.upper()
        vuota = not any(c.isalpha() for r in stato['griglia'] for c in r)

        for r in range(stato['rows']):
            for c in range(stato['cols']):
                for o in ['O', 'V']:
                    if (o == 'O' and c + L > stato['cols']) or (o == 'V' and r + L > stato['rows']):
                        continue
                    match, incrocio = True, False
                    for i in range(L):
                        rr, cc = (r+i, c) if o == 'V' else (r, c+i)
                        cel = stato['griglia'][rr][cc]
                        if cel == '#':
                            match = False
                            break
                        if cel.isalpha():
                            if cel != p_upper[i]:
                                match = False
                                break
                            incrocio = True
                    if match and (vuota or incrocio):
                        validi.append({'r': r, 'c': c, 'o': o})
        return validi

    @staticmethod
    def calcola_numeri(stato):
        numeri = {}
        contatore = 1
        for r in range(stato['rows']):
            for c in range(stato['cols']):
                if stato['griglia'][r][c] == '#':
                    continue
                inizio_o = (c == 0 or stato['griglia'][r][c-1] == '#') and (c + 1 < stato['cols'] and stato['griglia'][r][c+1] != '#')
                inizio_v = (r == 0 or stato['griglia'][r-1][c] == '#') and (r + 1 < stato['rows'] and stato['griglia'][r+1][c] != '#')
                if inizio_o or inizio_v:
                    numeri[(r, c)] = contatore
                    contatore += 1
        return numeri

    @staticmethod
    def estrai_parole_da_griglia(stato):
        """
        Estrae tutte le sequenze di almeno 2 lettere dalla griglia attuale,
        separate in Orizzontali ('O') e Verticali ('V').
        """
        rows, cols = stato['rows'], stato['cols']
        grid = stato['griglia']
        numeri = MotoreArchitetto.calcola_numeri(stato)

        orizzontali = []
        verticali = []

        for r in range(rows):
            c = 0
            while c < cols:
                if grid[r][c].isalpha():
                    start_c = c
                    letters = []
                    while c < cols and grid[r][c].isalpha():
                        letters.append(grid[r][c].upper())
                        c += 1
                    if len(letters) >= 2:
                        orizzontali.append({
                            'p': "".join(letters),
                            'o': 'O',
                            'r': r + 1,
                            'c': start_c + 1,
                            'num': numeri.get((r, start_c))
                        })
                else:
                    c += 1

        for c in range(cols):
            r = 0
            while r < rows:
                if grid[r][c].isalpha():
                    start_r = r
                    letters = []
                    while r < rows and grid[r][c].isalpha():
                        letters.append(grid[r][c].upper())
                        r += 1
                    if len(letters) >= 2:
                        verticali.append({
                            'p': "".join(letters),
                            'o': 'V',
                            'r': start_r + 1,
                            'c': c + 1,
                            'num': numeri.get((start_r, c))
                        })
                else:
                    r += 1

        return orizzontali, verticali

    @staticmethod
    def _pulisci_testo_pdf(testo):
        return re.sub(r'[^\x20-\x7EÀ-ÿ]', '', str(testo))

    @staticmethod
    def genera_pdf(stato, completato, orizzontali_def, verticali_def):
        """
        Genera un PDF su una singola pagina A4 con:
        - Schema (completato oppure vuoto con sole caselle nere a bordino interno bianco e numeri)
        - Definizioni Orizzontali e Verticali affiancate su due colonne senza soluzioni
        """
        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=False, margin=10)
        pdf.add_page()

        margine_x = 10.0
        margine_top = 10.0
        limite_y_basso = 286.0
        larghezza_utile = 210.0 - 2 * margine_x  # 190.0 mm

        titolo = "Cruciverba - Schema Completato" if completato else "Cruciverba - Schema Vuoto"
        pdf.set_xy(margine_x, margine_top)
        pdf.set_font("Helvetica", "B", 14)
        pdf.set_text_color(0, 0, 0)
        pdf.cell(larghezza_utile, 7, MotoreArchitetto._pulisci_testo_pdf(titolo), ln=True, align="C")

        rows = stato['rows']
        cols = stato['cols']
        numeri = MotoreArchitetto.calcola_numeri(stato)

        max_grid_w = larghezza_utile
        max_grid_h = 102.0
        cell_size = min(max_grid_w / max(cols, 1), max_grid_h / max(rows, 1), 9.5)
        grid_w = cell_size * cols
        grid_h = cell_size * rows
        start_x = (210.0 - grid_w) / 2.0
        start_y = pdf.get_y() + 2.0

        pdf.set_line_width(0.7)
        pdf.set_draw_color(0, 0, 0)
        pdf.rect(start_x, start_y, grid_w, grid_h)

        for r in range(rows):
            for c in range(cols):
                x = start_x + c * cell_size
                y = start_y + r * cell_size
                val = stato['griglia'][r][c]

                pdf.set_line_width(0.25)
                pdf.set_draw_color(40, 40, 40)
                pdf.set_fill_color(255, 255, 255)
                pdf.rect(x, y, cell_size, cell_size, style="DF")

                if val == "#":
                    inset = max(0.8, cell_size * 0.09)
                    pdf.set_fill_color(0, 0, 0)
                    pdf.rect(x + inset, y + inset, cell_size - 2 * inset, cell_size - 2 * inset, style="F")
                else:
                    if (r, c) in numeri:
                        pdf.set_font("Helvetica", "", max(5.0, cell_size * 0.23))
                        pdf.set_text_color(85, 85, 85)
                        pdf.set_xy(x + 0.7, y + 0.4)
                        pdf.cell(cell_size - 1.0, cell_size * 0.28, str(numeri[(r, c)]), align="L")

                    if completato and val.isalpha():
                        pdf.set_font("Helvetica", "B", max(7.5, cell_size * 0.48))
                        pdf.set_text_color(50, 50, 50)
                        pdf.set_xy(x, y + cell_size * 0.22)
                        pdf.cell(cell_size, cell_size * 0.72, val, align="C")

        y_colonne = start_y + grid_h + 5.0
        altezza_disponibile = max(20.0, limite_y_basso - y_colonne - 6.0)

        gap_col = 6.0
        col_w = (larghezza_utile - gap_col) / 2.0  # 92.0 mm per colonna
        col_sx_x = margine_x
        col_dx_x = margine_x + col_w + gap_col

        max_voci = max(len(orizzontali_def), len(verticali_def), 1)
        # Stima compatta per mantenere entrambe le colonne dentro la singola pagina A4
        stima_righe_per_voce = 2.1
        altezza_necessaria = max_voci * stima_righe_per_voce * 3.8
        scala = min(1.0, altezza_disponibile / max(altezza_necessaria, 1.0))

        font_size = max(7.2, min(9.0, 8.8 * scala))
        interlinea = max(3.2, min(4.1, 3.9 * scala))

        def prepara_voci(voci):
            risultato = []
            for voce in voci:
                prefisso = f"{voce['num']}. " if voce.get('num') else f"(R{voce['r']} C{voce['c']}) "
                defn = EstrattoreDefinizioniWeb._maschera_soluzione(
                    voce.get('definizione', ''), voce.get('p', '')
                )
                riga = MotoreArchitetto._pulisci_testo_pdf(f"{prefisso}{defn}")
                if len(riga) > 105:
                    riga = riga[:102].rsplit(" ", 1)[0].rstrip(",;:") + "..."
                risultato.append(riga)
            return risultato

        voci_sx = prepara_voci(orizzontali_def)
        voci_dx = prepara_voci(verticali_def)

        def disegna_colonna(x_col, titolo_col, righe_voci):
            pdf.set_xy(x_col, y_colonne)
            pdf.set_font("Helvetica", "B", max(8.5, font_size + 1.0))
            pdf.set_text_color(0, 0, 0)
            pdf.cell(col_w, 5.0, MotoreArchitetto._pulisci_testo_pdf(titolo_col), ln=False)

            curr_y = y_colonne + 6.0
            pdf.set_font("Helvetica", "", font_size)
            pdf.set_text_color(45, 45, 45)

            if not righe_voci:
                pdf.set_xy(x_col, curr_y)
                pdf.set_font("Helvetica", "I", font_size)
                pdf.cell(col_w, interlinea, "Nessuna definizione.", ln=False)
                return

            for testo_voce in righe_voci:
                if curr_y + interlinea > limite_y_basso:
                    break
                pdf.set_xy(x_col, curr_y)
                y_prima = pdf.get_y()
                pdf.multi_cell(col_w, interlinea, testo_voce)
                curr_y = min(limite_y_basso, pdf.get_y() + (interlinea * 0.35))
                if pdf.get_y() == y_prima:
                    curr_y += interlinea

        # Linea verticale sottile centrale tra le due colonne
        x_divisore = col_sx_x + col_w + (gap_col / 2.0)
        y_fine_divisore = min(limite_y_basso, y_colonne + altezza_disponibile)
        if y_fine_divisore > y_colonne + 2.0:
            pdf.set_line_width(0.2)
            pdf.set_draw_color(170, 170, 170)
            pdf.line(x_divisore, y_colonne, x_divisore, y_fine_divisore)

        disegna_colonna(col_sx_x, "ORIZZONTALI", voci_sx)
        disegna_colonna(col_dx_x, "VERTICALI", voci_dx)        

        def scrivi_blocco_definizioni(titolo_sezione, voci):
            pdf.set_font("Helvetica", "B", 11)
            pdf.set_text_color(0, 0, 0)
            pdf.cell(0, 6, MotoreArchitetto._pulisci_testo_pdf(titolo_sezione), ln=True)
            if not voci:
                pdf.set_font("Helvetica", "I", 9.5)
                pdf.cell(0, 5, "Nessuna definizione presente.", ln=True)
                pdf.ln(2)
                return

            for voce in voci:
                prefisso = f"{voce['num']}. " if voce.get('num') else f"(R{voce['r']} C{voce['c']}) "
                definizione = EstrattoreDefinizioniWeb._maschera_soluzione(
                    voce.get('definizione', ''), voce.get('p', '')
                )

                pdf.set_font("Helvetica", "", 10)
                pdf.set_text_color(45, 45, 45)
                pdf.multi_cell(0, 4.8, MotoreArchitetto._pulisci_testo_pdf(f"{prefisso}{definizione}"))
                pdf.ln(1.5)

        scrivi_blocco_definizioni("ORIZZONTALI", orizzontali_def)
        pdf.ln(2)
        scrivi_blocco_definizioni("VERTICALI", verticali_def)

        output = pdf.output(dest="S")
        if isinstance(output, (bytes, bytearray)):
            return bytes(output)
        return output.encode("latin-1")

    @staticmethod
    def render_html(stato, anteprima=None):
        numeri = MotoreArchitetto.calcola_numeri(stato)
        html = '<table style="border-collapse: collapse; margin: 0 auto; border: 3px solid black; background-color: white;">'

        temp_grid = [r[:] for r in stato['griglia']]
        if anteprima:
            p, r, c, o = anteprima['p'], anteprima['r'], anteprima['c'], anteprima['o']
            for i in range(len(p)):
                rr, cc = (r+i, c) if o == 'V' else (r, c+i)
                if 0 <= rr < stato['rows'] and 0 <= cc < stato['cols']:
                    temp_grid[rr][cc] = f'<span style="color: rgb(0,123,255);">{p[i]}</span>'

        for r in range(stato['rows']):
            html += '<tr>'
            for c in range(stato['cols']):
                val = temp_grid[r][c]
                bg = "white"
                if val == "#":
                    cella_contenuto = '<div style="width: 32px; height: 32px; background-color: rgb(0,0,0);"></div>'
                elif val == " ":
                    cella_contenuto = "&nbsp;"
                elif str(val).startswith("<span"):
                    cella_contenuto = val
                else:
                    cella_contenuto = f'<span style="color: rgb(50,50,50);">{val}</span>'

                numero_html = f'<div style="position: absolute; top: 2px; left: 2px; font-size: 9px; color: rgb(85,85,85);">{numeri[(r,c)]}</div>' if (r,c) in numeri else ""

                html += f'<td style="border: 1px solid rgb(38,38,38); width: 40px; height: 40px; text-align: center; font-weight: bold; background: {bg}; position: relative; padding: 0;"><div style="position: relative; width: 100%; height: 100%; display: flex; align-items: center; justify-content: center;">{numero_html}{cella_contenuto}</div></td>'
            html += '</tr>'
        html += '</table>'
        return html

    @staticmethod
    def esporta_json(stato, titolo_schema=None, cache_definizioni=None):
        dati = {
            'rows': stato['rows'],
            'cols': stato['cols'],
            'titolo_schema': titolo_schema,
            'griglia': stato['griglia'],
            'parole_usate': stato['parole_usate'],
            'cache_definizioni': dict(cache_definizioni) if cache_definizioni else {},
        }
        return json.dumps(dati, ensure_ascii=False, indent=2)

    @staticmethod
    def importa_json(contenuto_bytes_o_str):
        if isinstance(contenuto_bytes_o_str, bytes):
            testo = contenuto_bytes_o_str.decode("utf-8")
        else:
            testo = str(contenuto_bytes_o_str)

        dati = json.loads(testo)
        rows = int(dati['rows'])
        cols = int(dati['cols'])
        griglia_raw = dati['griglia']

        if len(griglia_raw) != rows or any(len(r) != cols for r in griglia_raw):
            raise ValueError("Dimensioni della griglia non coerenti con righe e colonne.")

        nuovo_stato = MotoreArchitetto.inizializza_stato(rows, cols)
        nuovo_stato['griglia'] = [[str(cell)[0] if cell else ' ' for cell in row] for row in griglia_raw]
        nuovo_stato['parole_usate'] = list(dati.get('parole_usate', []))

        titolo_schema = dati.get('titolo_schema')
        cache_raw = dati.get('cache_definizioni', {})
        cache_pulita = {
            str(k).upper().strip(): str(v)
            for k, v in cache_raw.items()
            if str(k).strip()
        } if isinstance(cache_raw, dict) else {}

        return nuovo_stato, titolo_schema, cache_pulita

def _azzera_esiti_finali():
    st.session_state.pacchetto_finale = None
    st.session_state.verifica_definizioni = None
    st.session_state.blocco_pdf_attivo = False
    st.session_state.forza_generazione_pdf = False


def _costruisci_pacchetto_finale(stato, cache):
    orizz_raw, vert_raw = MotoreArchitetto.estrai_parole_da_griglia(stato)

    orizz_def = [
        {
            **item,
            "definizione": EstrattoreDefinizioniWeb.ottieni_definizione(item["p"], cache)
        }
        for item in orizz_raw
    ]

    vert_def = [
        {
            **item,
            "definizione": EstrattoreDefinizioniWeb.ottieni_definizione(item["p"], cache)
        }
        for item in vert_raw
    ]

    pdf_pieno = MotoreArchitetto.genera_pdf(stato, True, orizz_def, vert_def)
    pdf_vuoto = MotoreArchitetto.genera_pdf(stato, False, orizz_def, vert_def)

    return {
        "orizzontali": orizz_def,
        "verticali": vert_def,
        "pdf_pieno": pdf_pieno,
        "pdf_vuoto": pdf_vuoto
    }


def main():
    st.set_page_config(page_title="Editor Blindato", layout="wide")

    if 'schema' not in st.session_state:
        st.session_state.schema = MotoreArchitetto.inizializza_stato(13, 9)
    if 'cache_definizioni' not in st.session_state:
        st.session_state.cache_definizioni = {}
    if 'cache_lessico' not in st.session_state:
        st.session_state.cache_lessico = {"caricato": False, "parole": set()}        
    if 'pacchetto_finale' not in st.session_state:
        st.session_state.pacchetto_finale = None
    if 'verifica_definizioni' not in st.session_state:
        st.session_state.verifica_definizioni = None
    if 'blocco_pdf_attivo' not in st.session_state:
        st.session_state.blocco_pdf_attivo = False
    if 'forza_generazione_pdf' not in st.session_state:
        st.session_state.forza_generazione_pdf = False

    stato = st.session_state.schema

    with st.sidebar:
        st.title("⚙️ Pannello di controllo")
        st.header("📐 Seleziona Schema")

        formati = {
            "Incroci obbligati": (13, 9),
            "Ricerca di parole crociate": (12, 14),
            "Parole crociate senza schema": (12, 22),
            "Parole crociate bifrontali": (12, 18)
        }

        scelta = st.selectbox("Scegli formato:", list(formati.keys()))
        rows, cols = formati[scelta]

        if 'titolo_schema' not in st.session_state:
            st.session_state.titolo_schema = scelta

        if st.button("Applica Schema"):
            st.session_state.schema = MotoreArchitetto.inizializza_stato(rows, cols)
            st.session_state.titolo_schema = scelta
            _azzera_esiti_finali()
            st.rerun()

        st.divider()
        st.subheader("✍️ Inserimento Parola")
        p_in = st.text_input("Parola (libera):", key="input_parola").upper().strip()
        anteprima_data = None

        if p_in:
            risultato = MotoreArchitetto.trova_incastri(stato, p_in)
            if risultato:
                idx = st.selectbox("Posizioni:", range(len(risultato)), format_func=lambda x: f"{risultato[x]['o']} - R{risultato[x]['r']+1}, C{risultato[x]['c']+1}")
                anteprima_data = {'p': p_in, 'r': risultato[idx]['r'], 'c': risultato[idx]['c'], 'o': risultato[idx]['o']}

                def conferma_parola():
                    MotoreArchitetto.inserisci_parola(
                        stato,
                        p_in,
                        risultato[idx]['r'],
                        risultato[idx]['c'],
                        risultato[idx]['o']
                    )
                    st.session_state["input_parola"] = ""
                    _azzera_esiti_finali()

                st.button("🚀 CONFERMA E SCRIVI", on_click=conferma_parola)
            else:
                st.error("Nessun incastro possibile.")

        st.divider()
        st.subheader("⬛ Caselle Nere")
        c1, c2 = st.columns(2)
        r_n = c1.number_input("Riga", 1, stato['rows'], 1) - 1
        c_n = c2.number_input("Col", 1, stato['cols'], 1) - 1

        if st.button("Metti/Togli Nera"):
            MotoreArchitetto.toggle_nera(stato, r_n, c_n)
            _azzera_esiti_finali()
            st.rerun()

        st.divider()
        st.subheader("🔄 Controllo Mosse")
        c1, c2 = st.columns(2)
        if c1.button("⬅️ ANNULLA"):
            if MotoreArchitetto.annulla(stato):
                _azzera_esiti_finali()
                st.rerun()
        if c2.button("➡️ RIPRISTINA"):
            if MotoreArchitetto.ripristina(stato):
                _azzera_esiti_finali()
                st.rerun()

        st.divider()
        st.subheader("💾 Salva / Carica Bozza")

        st.download_button(
            label="💾 Salva Bozza (JSON)",
            data=MotoreArchitetto.esporta_json(
                stato,
                titolo_schema=st.session_state.get("titolo_schema"),
                cache_definizioni=st.session_state.get("cache_definizioni"),
            ).encode("utf-8"),
            file_name="cruciverba_bozza.json",
            mime="application/json",
            use_container_width=True
        )

        file_bozza = st.file_uploader("Carica bozza salvata:", type=["json"], key="upload_bozza")
        if file_bozza is not None:
            bozza_id = f"{file_bozza.name}_{file_bozza.size}"
            if st.session_state.get("ultima_bozza_caricata") != bozza_id:
                try:
                    nuovo_stato, titolo_caricato, cache_caricata = MotoreArchitetto.importa_json(file_bozza.getvalue())
                    st.session_state.schema = nuovo_stato
                    if titolo_caricato:
                        st.session_state.titolo_schema = titolo_caricato
                    st.session_state.cache_definizioni.update(cache_caricata)
                    st.session_state.ultima_bozza_caricata = bozza_id
                    _azzera_esiti_finali()
                    st.success("Bozza, formato e cache definizioni caricati correttamente.")
                    st.rerun()
                except Exception as e:
                    st.error(f"File bozza non valido: {e}")
                    
        st.divider()
        st.subheader("🗑️ Elimina Parola")
        st.text_input("Scrivi parola da rimuovere:", key="del_parola")

        def esegui_rimozione_parola():
            parola_target = st.session_state.get("del_parola", "").strip().upper()
            if MotoreArchitetto.elimina_parola(stato, parola_target):
                st.session_state["esito_elimina"] = ("ok", f"Parola '{parola_target}' rimossa!")
                st.session_state["del_parola"] = ""
                _azzera_esiti_finali()
            else:
                st.session_state["esito_elimina"] = ("err", "Parola non trovata!")

        st.button("Rimuovi dallo schema", on_click=esegui_rimozione_parola)

        if st.session_state.get("esito_elimina"):
            stato_msg, testo_msg = st.session_state.pop("esito_elimina")
            if stato_msg == "ok":
                st.success(testo_msg)
            else:
                st.error(testo_msg)

        st.divider()
        st.subheader("📦 Finalizza Schema")

        if st.button("✅ VERIFICA DEFINIZIONI", use_container_width=True):
            with st.spinner("Verifica esistenza e qualità delle definizioni su Dizy, Treccani e fonti web..."):
                esito = EstrattoreDefinizioniWeb.verifica_definizioni(
                    stato, st.session_state.cache_definizioni, st.session_state.cache_lessico
                )
                st.session_state.verifica_definizioni = esito
                st.session_state.forza_generazione_pdf = False
                if not esito["tutto_ok"]:
                    st.session_state.blocco_pdf_attivo = True
                    st.session_state.pacchetto_finale = None
                else:
                    st.session_state.blocco_pdf_attivo = False
            st.rerun()

        if st.button("🧩 GENERA SCHEMI E DEFINIZIONI", use_container_width=True):
            with st.spinner("Controllo definizioni e generazione schemi..."):
                esito = EstrattoreDefinizioniWeb.verifica_definizioni(
                    stato, st.session_state.cache_definizioni, st.session_state.cache_lessico
                )

                st.session_state.verifica_definizioni = esito

                if not esito["tutto_ok"] and not st.session_state.forza_generazione_pdf:
                    st.session_state.blocco_pdf_attivo = True
                    st.session_state.pacchetto_finale = None
                else:
                    st.session_state.blocco_pdf_attivo = False
                    st.session_state.pacchetto_finale = _costruisci_pacchetto_finale(
                        stato, st.session_state.cache_definizioni
                    )
                    st.session_state.forza_generazione_pdf = False
            st.rerun()

        if st.session_state.blocco_pdf_attivo:
            st.warning(
                "Generazione PDF bloccata: ci sono definizioni mancanti o con errori."
            )
            if st.button("⚠️ FORZA GENERAZIONE PDF", use_container_width=True):
                with st.spinner("Generazione forzata dei PDF in corso..."):
                    st.session_state.forza_generazione_pdf = True
                    st.session_state.blocco_pdf_attivo = False
                    st.session_state.pacchetto_finale = _costruisci_pacchetto_finale(
                        stato, st.session_state.cache_definizioni
                    )
                    st.session_state.forza_generazione_pdf = False
                st.rerun()

        if st.session_state.pacchetto_finale:
            st.download_button(
                label="📥 Scarica PDF Schema Pieno",
                data=st.session_state.pacchetto_finale["pdf_pieno"],
                file_name="cruciverba_pieno.pdf",
                mime="application/pdf",
                use_container_width=True
            )
            st.download_button(
                label="📥 Scarica PDF Schema Vuoto",
                data=st.session_state.pacchetto_finale["pdf_vuoto"],
                file_name="cruciverba_vuoto.pdf",
                mime="application/pdf",
                use_container_width=True
            )

    st.title(f"🧩 {st.session_state.titolo_schema}")

    codice_tabella = MotoreArchitetto.render_html(stato, anteprima_data)

    if hasattr(st, "html"):
        st.html(codice_tabella)
    else:
        st.markdown(codice_tabella, unsafe_allow_html=True)

    if st.session_state.verifica_definizioni:
        esito = st.session_state.verifica_definizioni
        if esito["totale"] == 0:
            st.warning("Nessuna parola di almeno 2 lettere trovata nella griglia da verificare.")
        elif esito["tutto_ok"]:
            st.success(f"Verifica completata: tutte le {esito['totale']} definizioni sono presenti e senza errori.")
        else:
            st.error(
                f"Generazione PDF bloccata: {len(esito['problemi'])} su {esito['totale']} voci presentano definizioni mancanti o errori."
            )
            for prob in esito["problemi"]:
                rif = f"{prob['num']}. " if prob.get("num") else f"R{prob['r']} C{prob['c']} - "
                st.write(f"- **{prob['direzione']}** ({rif}voce da {len(prob['p'])} lettere): {prob['motivo']}")

    st.divider()
    col1, col2 = st.columns(2)

    if st.session_state.pacchetto_finale:
        orizz_mostra = st.session_state.pacchetto_finale["orizzontali"]
        vert_mostra = st.session_state.pacchetto_finale["verticali"]
    else:
        orizz_mostra = [
            {**item, "definizione": None}
            for item in stato['parole_usate'] if item['o'] == 'O'
        ]
        vert_mostra = [
            {**item, "definizione": None}
            for item in stato['parole_usate'] if item['o'] == 'V'
        ]

    with col1:
        st.subheader("Orizzontali")
        if orizz_mostra:
            for item in orizz_mostra:
                num_txt = f"{item['num']}. " if item.get('num') else f"R{item['r']} C{item['c']}: "
                if item.get("definizione"):
                    defn_pulita = EstrattoreDefinizioniWeb._maschera_soluzione(
                        item["definizione"], item["p"]
                    )
                    st.write(f"**{num_txt}**{defn_pulita}")
                else:
                    st.write(f"**{num_txt}**({len(item['p'])} lettere)")
        else:
            st.write("Nessuna definizione.")

    with col2:
        st.subheader("Verticali")
        if vert_mostra:
            for item in vert_mostra:
                num_txt = f"{item['num']}. " if item.get('num') else f"R{item['r']} C{item['c']}: "
                if item.get("definizione"):
                    defn_pulita = EstrattoreDefinizioniWeb._maschera_soluzione(
                        item["definizione"], item["p"]
                    )
                    st.write(f"**{num_txt}**{defn_pulita}")
                else:
                    st.write(f"**{num_txt}**({len(item['p'])} lettere)")
        else:
            st.write("Nessuna definizione.")


if __name__ == "__main__":
    main()
