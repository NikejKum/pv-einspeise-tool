import streamlit as st
import pandas as pd
from datetime import datetime
import os

# --------------------------------------------------
# Seitentitel und Layout
# --------------------------------------------------
st.set_page_config(page_title="PV-Einspeise-Auswertung", layout="wide")
st.title("PV-Einspeise-Auswertung mit Schwelle und Tarifen")

st.markdown(
    "Dieses Tool wertet Viertelstunden-Messdateien (CSV oder Excel) aus. "
    "Es erkennt automatisch Energiegemeinschaft-Dateien und wertet nur "
    "**„Erzeugung lt Messung“** aus. Es können eine oder mehrere Dateien "
    "(Monate oder Jahr) hochgeladen werden; die Auswertung erfolgt immer pro Monat."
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
    ["ÖMAG Monatstarife 2024/2025 (automatisch)", "Fixer Einspeisetarif (für alle Monate)"]
)

fixer_tarif_ct = None
if tarif_mode == "Fixer Einspeisetarif (für alle Monate)":
    fixer_tarif_ct = st.number_input(
        "Fixer Einspeisetarif (ct/kWh, gilt für alle enthaltenen Monate)",
        value=8.0,
        min_value=0.0
    )

# --------------------------------------------------
# ÖMAG-Tarife 2024 und 2025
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

# --------------------------------------------------
# Datei-Upload (eine oder mehrere Dateien)
# --------------------------------------------------
st.subheader("Messdatei(en) hochladen")
uploaded_files = st.file_uploader(
    "CSV oder Excel mit Viertelstundenwerten auswählen (eine oder mehrere Dateien)",
    type=["csv", "xlsx", "xls"],
    accept_multiple_files=True
)

# --------------------------------------------------
# Verarbeitung
# --------------------------------------------------
if uploaded_files:
    dfs = []
    detected_years = set()

    for uploaded_file in uploaded_files:
        name = uploaded_file.name
        ext = os.path.splitext(name)[1].lower()

        # 1) Datei laden
        try:
            if ext == ".csv":
                df_raw = pd.read_csv(uploaded_file, sep=";", decimal=",", encoding="latin-1")
            else:
                df_raw = pd.read_excel(uploaded_file, engine="openpyxl")
        except Exception as e:
            st.error(f"Fehler beim Einlesen von **{name}**: {e}")
            st.stop()

        # 2) Energiegemeinschaft erkennen
        is_eg = (
            "OBIS Kurzbeschreibung" in df_raw.columns
            and (df_raw["OBIS Kurzbeschreibung"] == "Erzeugung lt Messung").any()
        )

        if is_eg:
            st.info(f"Energiegemeinschaft-Datei erkannt ({name}) – es wird nur **„Erzeugung lt Messung“** ausgewertet.")
            df_use = df_raw[df_raw["OBIS Kurzbeschreibung"] == "Erzeugung lt Messung"].copy()
            if "Startdatum" not in df_use.columns:
                st.error(f"In der Datei **{name}** fehlt die Spalte 'Startdatum'.")
                st.stop()
            zeit_col = "Startdatum"
        else:
            df_use = df_raw.copy()
            if "Startdatum" in df_use.columns:
                zeit_col = "Startdatum"
            elif "Zeit" in df_use.columns:
                zeit_col = "Zeit"
            else:
                st.error(f"Konnte in **{name}** keine Zeitspalte finden (erwartet 'Startdatum' oder 'Zeit').")
                st.stop()

        if "Wert" not in df_use.columns:
            st.error(f"In der Datei **{name}** fehlt die Spalte 'Wert' mit den kWh-Werten.")
            st.stop()

        # 3) Zeitspalte konvertieren (deutsches Datumsformat zulassen)
        try:
            df_use[zeit_col] = pd.to_datetime(df_use[zeit_col], dayfirst=True, errors="coerce")
        except Exception as e:
            st.error(f"Konnte die Zeitspalte '{zeit_col}' in **{name}** nicht umwandeln: {e}")
            st.stop()

        df_use = df_use.dropna(subset=[zeit_col])

        # erkannte Jahre merken
        detected_years.update(df_use[zeit_col].dt.year.unique().tolist())

        dfs.append(df_use[[zeit_col, "Wert"]])

    if not dfs:
        st.warning("Keine auswertbaren Daten gefunden.")
        st.stop()

    # 4) Alle Dateien zusammenführen
    df_all = pd.concat(dfs, ignore_index=True)
    df_all["Wert"] = df_all["Wert"].astype(float)

    # --------------------------------------------------
    # ÖMAG-Jahr automatisch wählen (falls Modus ÖMAG)
    # --------------------------------------------------
    if tarif_mode.startswith("ÖMAG"):
        if len(detected_years) == 0:
            st.error("Konnte kein Messjahr aus den Daten ermitteln.")
            st.stop()
        elif len(detected_years) == 1:
            jahr_auto = int(list(detected_years)[0])
        else:
            # mehrere Jahre – konservativ das jüngste Jahr wählen
            jahr_auto = int(max(detected_years))

        if jahr_auto == 2024:
            tarife_basis = oemag_2024
        elif jahr_auto == 2025:
            tarife_basis = oemag_2025
        else:
            st.error(f"Für das erkannte Jahr {jahr_auto} sind keine ÖMAG-Tarife hinterlegt.")
            st.stop()

        st.markdown(
            f"Erkannte Messjahre: **{', '.join(str(j) for j in sorted(detected_years))}** – "
            f"es werden die ÖMAG-Tarife **{jahr_auto}** verwendet."
        )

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
        jahr_auto = None

    # 5) Monats-Key & Schwellenanteil
    zeiten = df_all[zeit_col]
    werte = df_all["Wert"]

    df_monatsbasis = pd.DataFrame()
    df_monatsbasis["MonatKey"] = zeiten.dt.strftime("%Y%m")
    df_monatsbasis["Wert"] = werte

    schwelle_kwh = schwelle_kw * (intervall_min / 60.0)
    df_monatsbasis["über_Schwelle"] = (df_monatsbasis["Wert"] - schwelle_kwh).clip(lower=0)

    # 6) Monats-Summen
    monats_summen = df_monatsbasis.groupby("MonatKey").agg(
        einspeisung_kwh=("Wert", "sum"),
        ueber_schwelle_kwh=("über_Schwelle", "sum"),
    ).reset_index()

    # 7) Tarif- und Erlösberechnung pro Monat
    rows = []
    gesamt_einspeisung = 0.0
    gesamt_ueber = 0.0
    gesamt_verg = 0.0
    gesamt_geb = 0.0

    for _, row in monats_summen.sort_values("MonatKey").iterrows():
        monat_key = str(row["MonatKey"])
        total_kwh = float(row["einspeisung_kwh"])
        ueber_kwh = float(row["ueber_schwelle_kwh"])

        if tarif_mode == "Fixer Einspeisetarif (für alle Monate)":
            tarif_ct = fixer_tarif_ct
        else:
            if monat_key not in tarife:
                st.warning(f"Kein ÖMAG-Tarif für Monat {monat_key} gefunden – Monat wird übersprungen.")
                continue
            tarif_ct = float(tarife[monat_key])

        tarif_eur = tarif_ct / 100.0
        verguetung = total_kwh * tarif_eur
        gebuehr = ueber_kwh * (gebuehr_ct / 100.0)
        netto = verguetung - gebuehr

        jahr_m = monat_key[:4]
        mon_m = monat_key[4:]
        label = f"{mon_m}.{jahr_m}"

        rows.append({
            "Zeitraum (Monat)": label,
            "Einspeisung (kWh)": round(total_kwh, 2),
            f"Über {schwelle_kw:.1f} kW (kWh)": round(ueber_kwh, 2),
            "Tarif (ct/kWh)": round(tarif_ct, 3),
            "Vergütung (€)": round(verguetung, 2),
            f"Gebühr über {schwelle_kw:.1f} kW (€)": round(gebuehr, 2),
            "Ertrag nach Gebühr (€)": round(netto, 2),
            "##sort_key": monat_key,
        })

        gesamt_einspeisung += total_kwh
        gesamt_ueber += ueber_kwh
        gesamt_verg += verguetung
        gesamt_geb += gebuehr

    if not rows:
        st.warning("Keine auswertbaren Monatsdaten gefunden.")
        st.stop()

    df_res = pd.DataFrame(rows).sort_values("##sort_key")

    # 8) GESAMT-Zeile
    if gesamt_einspeisung > 0:
        avg_tarif_ct = gesamt_verg / gesamt_einspeisung * 100.0
    else:
        avg_tarif_ct = 0.0

    total_row = {
        "Zeitraum (Monat)": "GESAMT",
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

    # Anzeige
    st.subheader("Ergebnis-Tabelle")
    st.dataframe(df_res, use_container_width=True)

    # Download
    csv_data = df_res.to_csv(index=False).encode("utf-8")
    st.download_button(
        "Ergebnis als CSV herunterladen",
        data=csv_data,
        file_name="pv_auswertung.csv",
        mime="text/csv"
    )

    # Hinweise
    if tarif_mode == "Fixer Einspeisetarif (für alle Monate)":
        st.markdown(
            f"- Verwendeter fixer Einspeisetarif: **{fixer_tarif_ct:.3f} ct/kWh** für alle Monate."
        )
    else:
        st.markdown(
            f"- ÖMAG-Tarife wurden automatisch anhand der Messjahre gewählt "
            f"(z.B. {jahr_auto}). Werte oben bei Bedarf anpassbar."
        )

    st.markdown(
        f"- Gebühr: **{gebuehr_ct:.2f} ct/kWh** auf den Anteil über **{schwelle_kw:.1f} kW**."
    )

else:
    st.info("Bitte eine oder mehrere CSV- oder Excel-Dateien mit Viertelstundenwerten hochladen.")
