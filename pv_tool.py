import streamlit as st
import pandas as pd
from datetime import datetime

# --------------------------------------------------
# Seitentitel und Layout
# --------------------------------------------------
st.set_page_config(page_title="PV-Einspeise-Auswertung", layout="wide")
st.title("PV-Einspeise-Auswertung mit Schwelle und Tarifen")

st.markdown(
    "Dieses Tool wertet Viertelstunden-CSV-Dateien im ÖMAG-Format aus "
    "(Spalte **Wert** in kWh) und berechnet Einspeisung, Anteil über der "
    "Schwelle sowie Vergütung und Gebühren."
)

# --------------------------------------------------
# Grundeinstellungen: Schwelle & Gebühr
# --------------------------------------------------
col1, col2, col3 = st.columns(3)
with col1:
    schwelle_kw = st.number_input("Schwelle (kW)", value=7.0, min_value=0.0)
with col2:
    gebuehr_ct = st.number_input("Gebühr über Schwelle (ct/kWh)", value=2.0, min_value=0.0)
with col3:
    intervall_min = st.number_input("Intervalllänge (Minuten)", value=15, min_value=1)

intervall_stunden = intervall_min / 60.0
schwelle_kwh = schwelle_kw * intervall_stunden

st.markdown(
    f"- Schwelle pro Intervall: **{schwelle_kwh:.3f} kWh** "
    f"(= {schwelle_kw:.1f} kW × {intervall_min} min)"
)

# --------------------------------------------------
# Tarif-Modus: ÖMAG oder fixer Tarif
# --------------------------------------------------
st.subheader("Tarif-Einstellungen")

tarif_mode = st.radio(
    "Tarif-Modus wählen",
    ["ÖMAG Monatstarife 2024/2025", "Fixer Einspeisetarif (für alle Monate)"]
)

fixer_tarif_ct = None
if tarif_mode == "Fixer Einspeisetarif (für alle Monate)":
    fixer_tarif_ct = st.number_input(
        "Fixer Einspeisetarif (ct/kWh, gilt für alle hochgeladenen Monate)",
        value=8.0,
        min_value=0.0
    )

# --------------------------------------------------
# ÖMAG-Tarife 2024 und 2025
# (Werte können bei Bedarf manuell angepasst werden)
# --------------------------------------------------
oemag_2024 = {
    "202401": 9.79,
    "202402": 9.79,
    "202403": 8.24,
    "202404": 7.77,
    "202405": 7.77,
    "202406": 7.77,
    "202407": 7.87,
    "202408": 7.77,
    "202409": 7.77,
    "202410": 9.75,
    "202411": 9.96,
    "202412": 9.96,
}

oemag_2025 = {
    "202501": 9.73,
    "202502": 9.73,
    "202503": 6.007,
    "202504": 5.855,
    "202505": 5.855,
    "202506": 5.855,
    "202507": 5.965,
    "202508": 5.892,
    "202509": 5.892,
    "202510": 9.008,
    "202511": 9.167,
    "202512": 9.167,
}

if tarif_mode == "ÖMAG Monatstarife 2024/2025":
    jahr = st.selectbox("ÖMAG-Tarifjahr", ["2024", "2025"])
    tarife_basis = oemag_2024 if jahr == "2024" else oemag_2025
else:
    jahr = None
    tarife_basis = {}

# Tarife anpassbar anzeigen (nur im ÖMAG-Modus)
if tarif_mode == "ÖMAG Monatstarife 2024/2025":
    st.markdown("**Monatstarife (ct/kWh) – bei Bedarf anpassen:**")
    cols = st.columns(4)
    tarife = {}
    keys = sorted(tarife_basis.keys())
    for i, key in enumerate(keys):
        col = cols[i % 4]
        with col:
            tarife[key] = col.number_input(
                key,
                value=float(tarife_basis[key]),
                key=f"tarif_{key}"
            )
else:
    tarife = {}

# --------------------------------------------------
# Hilfsfunktionen: Zeitraum & Monatsschlüssel aus Dateiname
# --------------------------------------------------
def monat_key_from_filename(name: str) -> str:
    """
    Ermittelt YYYYMM aus dem LETZTEN Datumspaar im Dateinamen
    (Zeitraum der Messwerte, nicht Download-Datum vorne).

    Beispiel:
      20251206-AT-Format-...-20250301-20250331-QH.csv
      -> Monats-Key = 202503
    """
    parts = name.split("-")
    # von hinten nach vorne durchsuchen
    for p in reversed(parts):
        if len(p) == 8 and p.isdigit():
            return p[:6]  # YYYYMM
    return "unbekannt"


def zeitraum_aus_filename(name: str) -> str:
    """
    Erzeugt eine gut lesbare Bezeichnung aus Start- und Enddatum
    im Dateinamen, z.B. 'Sep 2025 (01.09.–30.09.)'.
    """
    parts = name.split("-")
    for i in range(len(parts) - 1):
        if len(parts[i]) == 8 and parts[i].isdigit() and len(parts[i + 1]) == 8 and parts[i + 1].isdigit():
            try:
                start = datetime.strptime(parts[i], "%Y%m%d")
                ende = datetime.strptime(parts[i + 1], "%Y%m%d")
                return start.strftime("%b %Y") + f" ({start.strftime('%d.%m.')}–{ende.strftime('%d.%m.')})"
            except Exception:
                continue
    return name  # Fallback: kompletter Dateiname

# --------------------------------------------------
# CSV-Upload
# --------------------------------------------------
st.subheader("Monats-CSV-Dateien hochladen")
uploaded_files = st.file_uploader(
    "ÖMAG-CSV-Dateien (Viertelstundenwerte, Spalte 'Wert') auswählen",
    type=["csv"],
    accept_multiple_files=True
)

# --------------------------------------------------
# Verarbeitung
# --------------------------------------------------
if uploaded_files:
    rows = []
    gesamt_einspeisung = 0.0
    gesamt_ueber = 0.0
    gesamt_verg = 0.0
    gesamt_geb = 0.0

    for uf in uploaded_files:
        name = uf.name
        monat_key = monat_key_from_filename(name)
        anzeige_monat = zeitraum_aus_filename(name)

        # Tarif bestimmen
        if tarif_mode == "Fixer Einspeisetarif (für alle Monate)":
            tarif_ct = fixer_tarif_ct
        else:
            if monat_key not in tarife:
                st.warning(
                    f"Für Datei **{name}** wurde kein passender ÖMAG-Tarif gefunden "
                    f"(Monatsschlüssel aus Zeitraum: {monat_key}). Datei wird übersprungen."
                )
                continue
            tarif_ct = float(tarife[monat_key])

        # CSV lesen (ÖMAG-Export: latin-1/Windows-1252)
        try:
            df = pd.read_csv(uf, sep=";", decimal=",", encoding="latin-1")
        except Exception as e:
            st.error(f"Fehler beim Einlesen von {name}: {e}")
            continue

        if "Wert" not in df.columns:
            st.error(f"In Datei **{name}** fehlt die Spalte 'Wert'.")
            continue

        total_kwh = float(df["Wert"].sum())
        ueber_kwh = float((df["Wert"] - schwelle_kwh).clip(lower=0).sum())

        tarif_eur = tarif_ct / 100.0
        verguetung = total_kwh * tarif_eur
        gebuehr = ueber_kwh * (gebuehr_ct / 100.0)
        netto = verguetung - gebuehr

        rows.append({
            "Zeitraum (aus Datei)": anzeige_monat,
            "Einspeisung (kWh)": round(total_kwh, 2),
            f"Über {schwelle_kw:.1f} kW (kWh)": round(ueber_kwh, 2),
            "Tarif (ct/kWh)": round(tarif_ct, 3),
            "Vergütung (€)": round(verguetung, 2),
            f"Gebühr über {schwelle_kw:.1f} kW (€)": round(gebuehr, 2),
            "Ertrag nach Gebühr (€)": round(netto, 2),
            "##sort_key": monat_key,  # nur für Sortierung
        })

        gesamt_einspeisung += total_kwh
        gesamt_ueber += ueber_kwh
        gesamt_verg += verguetung
        gesamt_geb += gebuehr

    if rows:
        df_res = pd.DataFrame(rows).sort_values("##sort_key")

        # Gesamtreihe hinzufügen (Gesamt am Ende)
        if gesamt_einspeisung > 0:
            avg_tarif_ct = gesamt_verg / gesamt_einspeisung * 100.0
        else:
            avg_tarif_ct = 0.0

        total_row = {
            "Zeitraum (aus Datei)": "GESAMT",
            "Einspeisung (kWh)": round(gesamt_einspeisung, 2),
            f"Über {schwelle_kw:.1f} kW (kWh)": round(gesamt_ueber, 2),
            "Tarif (ct/kWh)": round(avg_tarif_ct, 3),
            "Vergütung (€)": round(gesamt_verg, 2),
            f"Gebühr über {schwelle_kw:.1f} kW (€)": round(gesamt_geb, 2),
            "Ertrag nach Gebühr (€)": round(gesamt_verg - gesamt_geb, 2),
            "##sort_key": "999999",
        }

        df_res = pd.concat([df_res, pd.DataFrame([total_row])], ignore_index=True)
        df_res = df_res.drop(columns=["##sort_key"])

        st.subheader("Ergebnis-Tabelle")
        st.dataframe(df_res, use_container_width=True)

        # Download als CSV
        csv_data = df_res.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Ergebnis als CSV herunterladen",
            data=csv_data,
            file_name="pv_auswertung.csv",
            mime="text/csv"
        )

        if tarif_mode == "Fixer Einspeisetarif (für alle Monate)":
            st.markdown(
                f"- Verwendeter fixer Einspeisetarif: **{fixer_tarif_ct:.3f} ct/kWh** für alle Dateien."
            )
        else:
            st.markdown(
                f"- Verwendete ÖMAG-Tarife des Jahres **{jahr}** (monatsgenau, anpassbar oben)."
            )

        st.markdown(
            f"- Gebühr: **{gebuehr_ct:.2f} ct/kWh** auf den Anteil über **{schwelle_kw:.1f} kW**."
        )
else:
    st.info("Bitte eine oder mehrere ÖMAG-CSV-Dateien hochladen.")
