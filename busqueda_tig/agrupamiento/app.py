import streamlit as st
import pdfplumber
import pandas as pd
import re
import urllib.parse
from pathlib import Path



CODIGOS_VALIDOS = {
    "IC",
    "CIE",
    "SC",
    "MB",
    "JI",
    "JS",
    "JU",
    "JM",
    "JV",
    "PP",
    "EP",
    "PA",
    "DA",
    "DC",
    "DE",
    "EE",
    "EL",
    "CFI",
    "ET",
    "MM",
    "MS",
    "ES",
    "ESB",
    "MT",
    "BS",
    "MA",
    "MC",
    "AS",
    "DM",
    "CENS",
    "DF",
    "DS",
    "MF",
    "CFP",
    "CFL",
    "IS",
    "AA",
    "AT",
    "AF",
    "AV",
    "AC",
    "AD",
    "AM",
    "AP",
    "FC",
    "ADULTOS",
    "ADULTO",
    "TJ",
    "TH",
    
}
TEXTOS_NO_ESCOLA = {
    "JUBILADO",
    "JUBILADA",
    "JUBILADO/A",
    "AP. EN SEDE",
    "SEDE"
}

# =========================
# CONFIGURACIÓN GENERAL
# =========================
st.set_page_config(page_title="Buscador de Mesas", layout="wide")

def detectar_mesa(texto):
    texto = texto.upper().strip()

    m = re.search(r"MESA\s*:?(\d+)", texto)
    if m:
        return m.group(1)

    if texto.isdigit():
        return texto

    return None

@st.cache_data
def cargar_personas_pdf(path):
    registros = []

    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            texto = page.extract_text()
            if not texto:
                continue

            mesa_actual = None

            for linea in texto.split("\n"):
                linea = linea.strip()

                # =========================
                # MESA (una por página)
                # =========================
                m_mesa = re.match(r"MESA:\s*(\d+.*)", linea)
                if m_mesa:
                    mesa_actual = m_mesa.group(1)
                    continue

                # =========================
                # FILA DE LA TABLA
                # =========================
                if not re.match(r"^(DNI|LC|LE)\s", linea):
                    continue

                partes = linea.split()

                if len(partes) < 4 or not mesa_actual:
                    continue

                tipo = partes[0]  # DNI
                documento = partes[1]  # número

                # Últimas columnas
                mesa_actual = partes[-1]
                distrito_escuela = partes[-2]

                # Nombre
                nombre = " ".join(partes[2:-2])

                registros.append(
                    {
                        "MESA": mesa_actual,
                        "TIPO": tipo,
                        "DOCUMENTO": documento,
                        "NOMBRE": nombre.strip(),
                        "DISTRITO_ESCUELA": distrito_escuela.strip(),
                    }
                )

    df = pd.DataFrame(registros)

    if df.empty:
        st.error("❌ No se extrajeron datos del PDF")

    # Normalización mínima
    df["NOMBRE"] = df["NOMBRE"].str.upper().str.strip()
    df["DISTRITO_ESCUELA"] = df["DISTRITO_ESCUELA"].str.upper().str.strip()

    return df


@st.cache_data
def cargar_agrupamientos_pdf(pdf_path):
    mesas = []
    mesa_actual = None

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            texto = page.extract_text()
            if not texto:
                continue

            for linea in texto.split("\n"):
                linea = linea.strip()

                # Detecta mesa
                if linea.startswith("MESA:"):
                    mesa_actual = {"mesa": linea, "escuelas": []}
                    mesas.append(mesa_actual)
                    continue

                # Detecta escuelas válidas (sin regex dura)
                if mesa_actual:
                    codigo = normalizar_codigo_escuela(linea)
                    if codigo:
                        mesa_actual["escuelas"].append(
                            {"original": linea, "codigo_norm": codigo}
                        )

    return mesas


def normalizar_codigo_escuela(texto):
    if not texto:
        return ""

    texto = texto.upper().strip()

    # excluir textos que no son escuelas
    if any(x in texto for x in TEXTOS_NO_ESCOLA):
        return ""

    # buscar patrón con o sin prefijo 0-069-
    for tipo in sorted(CODIGOS_VALIDOS, key=len, reverse=True):
        patron = rf"(?:\d-\d{{3}}-)?{tipo}\s*[-\s]*0*(\d+)"
        m = re.search(patron, texto)
        if m:
            return f"{tipo}{int(m.group(1))}"

    return ""



def buscar_agrupamiento_por_escuela(codigo_buscado, agrupamientos):
    """
    Devuelve el agrupamiento (mesa + escuelas)
    donde aparece el código buscado
    """
    for mesa in agrupamientos:
        for esc in mesa["escuelas"]:
            if esc["codigo_norm"] == codigo_buscado:
                return mesa
    return None


# =========================
# CARGA DE DATOS
# =========================
BASE_DIR = Path(__file__).parent

df_personas = cargar_personas_pdf(
    BASE_DIR / "archivos" / "padron-con-corte-por-mesa.pdf"
)

# EXTRAER NUMERO DE MESA
df_personas["NUM_MESA"] = (
    df_personas["MESA"]
    .str.extract(r"(\d+)", expand=False)
)

df_personas["NUM_MESA"] = pd.to_numeric(df_personas["NUM_MESA"], errors="coerce")

df_personas = df_personas.dropna(subset=["NUM_MESA"])
df_personas["NUM_MESA"] = df_personas["NUM_MESA"].astype(int)

df_agrup = cargar_agrupamientos_pdf(BASE_DIR / "archivos" / "agrupamiento.pdf")
mapa_mesas = {}

for agrup in df_agrup:
    texto = agrup["mesa"]

    numero = re.search(r"\d+", texto)

    if numero:
        mapa_mesas[int(numero.group())] = texto

# Cruce por ESCUELA
# df_final = df_personas.merge(
#    df_agrup,
#    on="ESCUELA",
#    how="left",
#    suffixes=("_PERSONA", "_AGRUP")
# )
df_personas["CODIGO_ESCUELA"] = df_personas["DISTRITO_ESCUELA"].apply(
    normalizar_codigo_escuela
)

df_final = df_personas.copy()


def armar_texto_whatsapp(df, df_agrup):
    lineas = []

    for _, row in df.iterrows():

        mesa_num = int(re.search(r"\d+", str(row["MESA"])).group())

        # Buscar texto completo de la mesa
        texto_mesa = f"Mesa {mesa_num}"

        for agrup in df_agrup:
            texto = agrup["mesa"]
            num = re.search(r"\d+", texto)

            if num and int(num.group()) == mesa_num:
                texto_mesa = texto
                break

        lineas.append(
            f"📍 {texto_mesa}\n"
            f"DNI: {row['DOCUMENTO']}\n"
            f"Nombre: {row['NOMBRE']}\n"
            f"Escuela: {row['DISTRITO_ESCUELA']}\n"
            f"{'-'*25}"
        )

    texto = "\n".join(lineas)
    return urllib.parse.quote(texto)


def armar_texto_whatsappAgrup(mesa, escuela, df):
    lineas = []

    # Encabezado
    lineas.append(f"📍 MESA: {mesa}")
    lineas.append("")
    lineas.append(f"🏫 {escuela}")
    lineas.append("")

    for _, row in df.iterrows():
        lineas.append(
            f"DNI: {row['DOCUMENTO']}\n" f"Nombre: {row['NOMBRE']}\n" f"{'-'*25}"
        )

    texto = "\n".join(lineas)
    return urllib.parse.quote(texto)


# =========================
# INTERFAZ
# =========================
st.title("🔍 Buscador de Personas y Mesas")

tab1, tab2 = st.tabs(["👤 Buscar persona", "🏫 Buscar escuela"])

# -------------------------
# TAB 1 - PERSONAS
# -------------------------

with tab1:
    with st.form("form_buscar_persona", clear_on_submit=False):
        busqueda = st.text_input(
            "Buscar por DNI o nombre",
            placeholder="Ej: 12123456 o nombre",
        )
        buscar = st.form_submit_button("🔍 Buscar")

    if buscar and busqueda:
        busqueda = busqueda.strip()

        res = df_final[
            df_final["DOCUMENTO"].astype(str).str.contains(busqueda, na=False)
            | df_final["NOMBRE"].str.contains(busqueda.upper(), na=False)
        ]

        if res.empty:
            st.warning("No se encontraron personas.")
        else:

            # 🔹 Mapear número de mesa a texto completo
            res_mostrar = res.copy()

            res_mostrar["MESA_TEXTO"] = res_mostrar["NUM_MESA"].map(mapa_mesas)

            # fallback por si alguna mesa no está en el mapa
            res_mostrar["MESA_TEXTO"] = res_mostrar["MESA_TEXTO"].fillna(
                res_mostrar["NUM_MESA"].apply(lambda x: f"Mesa {x}")
            )

            st.dataframe(
                res_mostrar[
                    ["MESA_TEXTO", "DOCUMENTO", "NOMBRE", "DISTRITO_ESCUELA"]
                ],
                use_container_width=True,
            )

            # 👉 SOLO SI HAY RESULTADOS
            texto_whatsapp = armar_texto_whatsapp(res,df_agrup)

            st.markdown(
                f"""
                <a href="https://wa.me/?text={texto_whatsapp}" target="_blank">
                    <button style="width:100%; font-size:16px;">
                        📲 Compartir por WhatsApp
                    </button>
                </a>
                """,
                unsafe_allow_html=True,
            )
if "modo_busqueda_tab2" not in st.session_state:
    st.session_state.modo_busqueda_tab2 = None
# -------------------------
# TAB 2 - BUSQUEDA GENERAL
# -------------------------
with tab2:

    st.subheader("🔎 Buscar escuela o mesa")

    busqueda = st.text_input(
        "Ingresar escuela o número de mesa",
        placeholder="Ej: MS5, IS46, EE501 o mesa 23"
    )

    if busqueda:

        import re

        numero = re.search(r"\d+", str(busqueda))

        # ======================
        # BUSQUEDA POR MESA
        # ======================
        if "mesa" in busqueda.lower() or busqueda.strip().isdigit():

            if numero:

                mesa_num = int(numero.group())

                personas_mesa = df_personas[
                    df_personas["NUM_MESA"] == mesa_num
                ]

                if not personas_mesa.empty:

                    texto_mesa = f"Mesa {mesa_num}"

                    # buscar texto completo en df_agrup
                    for agrup in df_agrup:
                        texto = agrup["mesa"]

                        num = re.search(r"\d+", texto)

                        if num and int(num.group()) == mesa_num:
                            texto_mesa = texto
                            break

                    st.success(f"📍 {texto_mesa}")

                    st.write(f"👥 {len(personas_mesa)} electores")

                    st.dataframe(
                        personas_mesa[
                            ["DOCUMENTO", "NOMBRE", "DISTRITO_ESCUELA"]
                        ],
                        use_container_width=True,
                        hide_index=True
                    )

                    texto_whatsapp = armar_texto_whatsappAgrup(texto_mesa,num.group(),personas_mesa)

                    st.markdown(
                        f"""
                        <a href="https://wa.me/?text={texto_whatsapp}" target="_blank">
                            <button style="width:100%; font-size:16px;">
                                📲 Compartir mesa por WhatsApp
                            </button>
                        </a>
                        """,
                        unsafe_allow_html=True,
                    )

                else:
                    st.warning("No se encontraron personas para esa mesa")

        # ======================
        # BUSQUEDA POR ESCUELA
        # ======================
        else:

            codigo = normalizar_codigo_escuela(busqueda)

            if not codigo:
                st.warning("No es una escuela válida.")

            else:

                agrup = buscar_agrupamiento_por_escuela(codigo, df_agrup)

                if not agrup:
                    st.warning("La escuela no pertenece a ningún agrupamiento.")

                else:

                    st.success(f"📍 {agrup['mesa']}")

                    for esc in agrup["escuelas"]:

                        codigo_esc = esc["codigo_norm"]

                        with st.expander(f"🏫 {esc['original']}"):

                            personas_escuela = df_personas[
                                df_personas["CODIGO_ESCUELA"] == codigo_esc
                            ]

                            if personas_escuela.empty:
                                st.info("Sin personas registradas")

                            else:

                                st.dataframe(
                                    personas_escuela[
                                        ["DOCUMENTO","NOMBRE","DISTRITO_ESCUELA"]
                                    ],
                                    use_container_width=True,
                                )

                                texto_whatsapp = armar_texto_whatsappAgrup(
                                    agrup["mesa"], esc["original"], personas_escuela
                                )

                                st.markdown(
                                    f"""
                                    <a href="https://wa.me/?text={texto_whatsapp}" target="_blank">
                                    <button style="width:100%; font-size:16px;">
                                        📲 Compartir padrón por WhatsApp
                                    </button>
                                    </a>
                                    """,
                                    unsafe_allow_html=True,
                                )

# =========================
# PIE
# =========================
st.caption("Datos cargados desde PDFs estáticos. Busqueda informativa 2026")
