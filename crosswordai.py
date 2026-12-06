import re
import html as html_lib
import requests
import streamlit as st
from fpdf import FPDF


class EstrattoreDefinizioniWeb:
    """
    Recupera definizioni da fonti web (Wiktionary IT -> Wikipedia IT),
    le adatta a uno stile sintetico da cruciverba e ne verifica la validita.
    """
    HEADERS = {
        "User-Agent": "CruciverbaArchitetto/1.0 (Streamlit App)"
    }

    MARKER_ERRORE = (
        "definizione non disponibile",
        "definizione non trovata",
        "errore",
    )

    @classmethod
    def _pulisci_testo(cls, testo):
        if not testo:
            return ""
        testo = html_lib.unescape(str(testo))
        testo = re.sub(r"<[^>]+>", " ", testo)
        testo = re.sub(r"\s+", " ", testo).strip()
        return testo

    @classmethod
    def _sintetizza_definizione(cls, parola, testo_grezzo):
        pulito = cls._pulisci_testo(testo_grezzo)
        if not pulito:
            return f"Definizione non trovata sul web per {parola}"

        frasi = re.split(r"(?<=[.!?;])\s+", pulito)
        prima = frasi[0].strip() if frasi else pulito
        prima = re.sub(r"^\s*[-•*]+\s*", "", prima)
        prima = re.sub(
            rf"^{re.escape(parola)}\s*(\([^)]*\))?\s*[:\-–—]\s*",
            "",
            prima,
            flags=re.IGNORECASE
        ).strip()

        if prima:
            prima = prima[0].upper() + prima[1:]
        prima = prima.rstrip(". ")

        if len(prima) > 135:
            troncata = prima[:132].rsplit(" ", 1)[0].rstrip(",;:")
            prima = f"{troncata}..."

        return prima if prima else f"Voce relativa a {parola.lower()}"

    @classmethod
    def _cerca_wiktionary(cls, parola):
        termine = parola.lower().strip()
        url = f"https://it.wiktionary.org/api/rest_v1/page/definition/{termine}"
        try:
            res = requests.get(url, headers=cls.HEADERS, timeout=5)
            if res.status_code != 200:
                return None
            dati = res.json()
            sezioni = []
            if isinstance(dati, dict):
                if "it" in dati:
                    sezioni.append(dati["it"])
                for lingua, voci in dati.items():
                    if lingua != "it":
                        sezioni.append(voci)

            for voci in sezioni:
                if not isinstance(voci, list):
                    continue
                for voce in voci:
                    definizioni = voce.get("definitions", [])
                    for item in definizioni:
                        def_testo = cls._pulisci_testo(item.get("definition", ""))
                        if def_testo and len(def_testo) > 3:
                            return cls._sintetizza_definizione(parola, def_testo)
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
        p = parola.upper().strip()
        if not p:
            return ""
        if p in cache:
            return cache[p]

        definizione = cls._cerca_wiktionary(p)
        if not definizione:
            definizione = cls._cerca_wikipedia(p)
        if not definizione:
            definizione = f"Definizione non disponibile online per {p}"

        cache[p] = definizione
        return definizione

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
    def verifica_definizioni(cls, stato, cache):
        orizz_raw, vert_raw = MotoreArchitetto.estrai_parole_da_griglia(stato)
        voci = [("Orizzontale", item) for item in orizz_raw] + [("Verticale", item) for item in vert_raw]

        valide = []
        problemi = []

        for direzione, item in voci:
            defn = cls.ottieni_definizione(item["p"], cache)
            ok, motivo = cls._valida_definizione(defn)
            record = {
                "direzione": direzione,
                "num": item.get("num"),
                "r": item["r"],
                "c": item["c"],
                "p": item["p"],
                "definizione": defn,
                "motivo": motivo,
            }
            if ok:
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
        MotoreArchitetto.salva_stato(stato)
        p = parola_da_eliminare.upper()
        nuova_lista = [item for item in stato['parole_usate'] if item['p'] != p]

        if len(nuova_lista) == len(stato['parole_usate']):
            return False

        stato['parole_usate'] = nuova_lista
        for r in range(stato['rows']):
            for c in range(stato['cols']):
                if stato['griglia'][r][c] != '#':
                    stato['griglia'][r][c] = ' '

        for item in stato['parole_usate']:
            p_curr, orient, r_curr, c_curr = item['p'], item['o'], item['r']-1, item['c']-1
            for i in range(len(p_curr)):
                rr, cc = (r_curr+i, c_curr) if orient == 'V' else (r_curr, c_curr+i)
                if 0 <= rr < stato['rows'] and 0 <= cc < stato['cols']:
                    stato['griglia'][rr][cc] = p_curr[i]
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
        Genera un PDF con:
        - Schema (completato con lettere oppure vuoto con sole caselle nere e numeri)
        - Definizioni divise in Orizzontali e Verticali (parola + definizione sotto)
        """
        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=True, margin=12)
        pdf.add_page()

        titolo = "Cruciverba - Schema Completato" if completato else "Cruciverba - Schema Vuoto"
        pdf.set_font("Helvetica", "B", 15)
        pdf.cell(0, 8, MotoreArchitetto._pulisci_testo_pdf(titolo), ln=True, align="C")
        pdf.ln(3)

        rows = stato['rows']
        cols = stato['cols']
        numeri = MotoreArchitetto.calcola_numeri(stato)

        max_w = 186.0
        max_h = 115.0
        cell_size = min(max_w / max(cols, 1), max_h / max(rows, 1), 11.0)
        grid_w = cell_size * cols
        start_x = (210.0 - grid_w) / 2.0
        start_y = pdf.get_y()

        pdf.set_line_width(0.7)
        pdf.set_draw_color(0, 0, 0)
        pdf.rect(start_x, start_y, grid_w, cell_size * rows)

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
                    inset = max(0.9, cell_size * 0.09)
                    pdf.set_fill_color(0, 0, 0)
                    pdf.rect(x + inset, y + inset, cell_size - 2 * inset, cell_size - 2 * inset, style="F")
                else:
                    if (r, c) in numeri:
                        pdf.set_font("Helvetica", "", max(5.5, cell_size * 0.24))
                        pdf.set_text_color(85, 85, 85)
                        pdf.set_xy(x + 0.8, y + 0.5)
                        pdf.cell(cell_size - 1.2, cell_size * 0.3, str(numeri[(r, c)]), align="L")

                    if completato and val.isalpha():
                        pdf.set_font("Helvetica", "B", max(8.0, cell_size * 0.48))
                        pdf.set_text_color(50, 50, 50)
                        pdf.set_xy(x, y + cell_size * 0.22)
                        pdf.cell(cell_size, cell_size * 0.72, val, align="C")

        pdf.set_xy(12, start_y + cell_size * rows + 6)
        pdf.set_text_color(0, 0, 0)

        def scrivi_blocco_definizioni(titolo_sezione, voci):
            pdf.set_font("Helvetica", "B", 11)
            pdf.set_text_color(0, 0, 0)
            pdf.cell(0, 6, MotoreArchitetto._pulisci_testo_pdf(titolo_sezione), ln=True)
            if not voci:
                pdf.set_font("Helvetica", "I", 9.5)
                pdf.cell(0, 5, "Nessuna parola presente.", ln=True)
                pdf.ln(2)
                return

            for voce in voci:
                prefisso = f"{voce['num']}. " if voce.get('num') else f"(R{voce['r']} C{voce['c']}) "
                parola = voce['p']
                definizione = voce['definizione']

                pdf.set_font("Helvetica", "B", 10)
                pdf.set_text_color(30, 30, 30)
                pdf.cell(0, 5, MotoreArchitetto._pulisci_testo_pdf(f"{prefisso}{parola}"), ln=True)

                pdf.set_font("Helvetica", "", 9.5)
                pdf.set_text_color(75, 75, 75)
                pdf.multi_cell(0, 4.5, MotoreArchitetto._pulisci_testo_pdf(f"   {definizione}"))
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

        if st.button("Applica Schema"):
            st.session_state.schema = MotoreArchitetto.inizializza_stato(rows, cols)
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
        st.subheader("🗑️ Elimina Parola")
        p_del = st.text_input("Scrivi parola da rimuovere:", key="del_parola").upper().strip()
        if st.button("Rimuovi dallo schema"):
            if MotoreArchitetto.elimina_parola(stato, p_del):
                st.success(f"Parola '{p_del}' rimossa!")
                st.session_state["del_parola"] = ""
                _azzera_esiti_finali()
                st.rerun()
            else:
                st.error("Parola non trovata!")

        st.divider()
        st.subheader("📦 Finalizza Schema")

        if st.button("✅ VERIFICA DEFINIZIONI", use_container_width=True):
            with st.spinner("Verifica esistenza e qualità delle definizioni sul web..."):
                esito = EstrattoreDefinizioniWeb.verifica_definizioni(
                    stato, st.session_state.cache_definizioni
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
                    stato, st.session_state.cache_definizioni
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

    st.title("🧩 Griglia Cruciverba")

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
                st.write(f"- **{prob['direzione']}** ({rif}**{prob['p']}**): {prob['motivo']}")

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
                st.write(f"{num_txt}**{item['p']}**")
                if item.get("definizione"):
                    st.write(item["definizione"])
        else:
            st.write("Nessuna parola.")

    with col2:
        st.subheader("Verticali")
        if vert_mostra:
            for item in vert_mostra:
                num_txt = f"{item['num']}. " if item.get('num') else f"R{item['r']} C{item['c']}: "
                st.write(f"{num_txt}**{item['p']}**")
                if item.get("definizione"):
                    st.write(item["definizione"])
        else:
            st.write("Nessuna parola.")


if __name__ == "__main__":
    main()
