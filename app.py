import streamlit as st
from streamlit_gsheets import GSheetsConnection
import pandas as pd
import datetime

# --- CONFIGURACIÓN DE PÁGINA MOBILE-FIRST ---
st.set_page_config(
    page_title="Mis Finanzas",
    page_icon="💰",
    layout="centered", # Centrado se ve mejor en móviles
    initial_sidebar_state="collapsed"
)

# --- ESTILOS CSS PARA MÓVIL ---
# Ocultamos elementos innecesarios y ajustamos padding
st.markdown("""
    <style>
    .main .block-container {
        padding-top: 2rem;
        padding-bottom: 2rem;
    }
    h1 {
        font-size: 1.8rem !important;
        text-align: center;
    }
    </style>
    """, unsafe_allow_html=True)

st.title("💰 Control Financiero")

# --- CONEXIÓN A GOOGLE SHEETS ---
conn = st.connection("gsheets", type=GSheetsConnection)

# --- FUNCIONES DE ACCESO A DATOS (CACHED) ---

def get_data(worksheet_name):
    try:
        # ttl=0 para asegurar datos frescos al recargar, o ajustar según necesidad
        df = conn.read(worksheet=worksheet_name, ttl=5)
        return df
    except Exception as e:
        # Usamos repr(e) para ver el error técnico completo
        st.error(f"⚠️ ERROR REAL: {repr(e)}") 
        return pd.DataFrame()

def save_transaction(fecha, tipo, categoria, monto, nota):
    try:
        # 1. Obtenemos datos actuales
        df_current = get_data("Movimientos")
        
        # 2. Creamos nueva fila
        new_row = pd.DataFrame([{
            "Fecha": fecha.strftime("%Y-%m-%d"),
            "Tipo": tipo,
            "Categoria": categoria,
            "Monto": float(monto),
            "Nota": nota,
            "Timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }])
        
        # 3. Concatenamos
        df_updated = pd.concat([df_current, new_row], ignore_index=True)
        
        # 4. Actualizamos Google Sheets
        conn.update(worksheet="Movimientos", data=df_updated)
        
        st.cache_data.clear() # Limpiamos caché para que el dashboard se actualice
        return True
    except Exception as e:
        st.error(f"Error al guardar: {e}")
        return False

# --- UI: NAVEGACIÓN ---
tab1, tab2 = st.tabs(["📝 Registrar", "📊 Dashboard"])

# --- PESTAÑA 1: REGISTRO ---
with tab1:
    st.header("Nueva Transacción")
    
    # Cargar categorías desde Config
    df_config = get_data("Config")
    if not df_config.empty and "Categorias" in df_config.columns:
        lista_categorias = df_config["Categorias"].dropna().tolist()
    else:
        lista_categorias = ["Salario", "Alimentación", "Transporte", "Deuda Mamá", "Varios"] # Fallback

    with st.form("transaction_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            fecha = st.date_input("Fecha", datetime.date.today())
        with col2:
            monto = st.number_input("Monto ($)", min_value=0.0, step=1000.0)

        tipo = st.selectbox("Tipo", ["Gasto Variable", "Gasto Fijo", "Ingreso", "Deuda", "Ahorro"])
        categoria = st.selectbox("Categoría", lista_categorias)
        nota = st.text_input("Nota (Opcional)")
        
        submitted = st.form_submit_button("💾 Guardar Transacción", use_container_width=True)

        if submitted:
            if monto > 0:
                with st.spinner("Guardando en la nube..."):
                    success = save_transaction(fecha, tipo, categoria, monto, nota)
                    if success:
                        st.success("¡Guardado exitosamente!")
            else:
                st.warning("El monto debe ser mayor a 0.")

# --- PESTAÑA 2: DASHBOARD ---
with tab2:
    st.header("Resumen Mensual")
    
    df = get_data("Movimientos")
    
    if not df.empty:
        # Preprocesamiento
        df["Fecha"] = pd.to_datetime(df["Fecha"])
        df["Monto"] = pd.to_numeric(df["Monto"])
        
        # Filtros de Fecha
        col_filtro1, col_filtro2 = st.columns(2)
        today = datetime.date.today()
        current_year = today.year
        years = sorted(df["Fecha"].dt.year.unique().tolist(), reverse=True)
        
        if not years: years = [current_year]
            
        with col_filtro1:
            selected_year = st.selectbox("Año", years)
        with col_filtro2:
            # Meses en español
            meses = {1:"Ene", 2:"Feb", 3:"Mar", 4:"Abr", 5:"May", 6:"Jun", 
                     7:"Jul", 8:"Ago", 9:"Sep", 10:"Oct", 11:"Nov", 12:"Dic"}
            selected_month_idx = st.selectbox("Mes", list(meses.keys()), format_func=lambda x: meses[x], index=today.month-1)

        # Filtrar Data
        mask = (df["Fecha"].dt.year == selected_year) & (df["Fecha"].dt.month == selected_month_idx)
        df_filtered = df[mask]

        # --- Lógica de KPIs ---
        # Ingresos
        total_ingresos = df_filtered[df_filtered["Tipo"] == "Ingreso"]["Monto"].sum()
        
        # Gastos (Fijos + Variables)
        total_gastos = df_filtered[df_filtered["Tipo"].isin(["Gasto Fijo", "Gasto Variable"])]["Monto"].sum()
        
        # Ahorros (No resta al balance operativo, pero se trackea)
        total_ahorro = df_filtered[df_filtered["Tipo"] == "Ahorro"]["Monto"].sum()
        
        # Pagos de Deuda
        total_deuda_pagada = df_filtered[df_filtered["Tipo"] == "Deuda"]["Monto"].sum()

        # Balance (Ingresos - Gastos - Deuda) -> Ahorro suele considerarse flujo saliente de caja, 
        # pero aquí depende de tu visión. Asumiremos: Ingresos - (Gastos + Deuda). El Ahorro es dinero que tienes.
        balance = total_ingresos - (total_gastos + total_deuda_pagada)

        # Visualización KPIs
        c1, c2, c3 = st.columns(3)
        c1.metric("Ingresos", f"${total_ingresos:,.0f}")
        c2.metric("Gastos", f"${total_gastos:,.0f}", delta_color="inverse")
        c3.metric("Balance", f"${balance:,.0f}", delta=f"{balance:,.0f}")

        st.markdown("---")

        # --- SECCIÓN DEUDA PRIORITARIA (MAMÁ) ---
        st.subheader("🎯 Meta Deuda: Mamá")
        
        # Configuración de la meta (Podría venir de la hoja Config también)
        META_DEUDA = 2000000 
        
        # Calcular total histórico pagado a esta categoría específica
        # Filtramos todo el DF histórico, no solo el mes
        mask_deuda = (df["Tipo"] == "Deuda") & (df["Categoria"].str.contains("Mamá", case=False, na=False))
        pagado_total = df[mask_deuda]["Monto"].sum()
        
        progreso = min(pagado_total / META_DEUDA, 1.0)
        st.progress(progreso)
        st.caption(f"Pagado: ${pagado_total:,.0f} / Meta: ${META_DEUDA:,.0f} ({progreso*100:.1f}%)")

        st.markdown("---")

        # --- TABLA RESUMEN POR CATEGORÍA ---
        st.subheader("Gasto por Categoría")
        if not df_filtered.empty:
            df_grouped = df_filtered[df_filtered["Tipo"] != "Ingreso"].groupby("Categoria")["Monto"].sum().reset_index()
            df_grouped = df_grouped.sort_values("Monto", ascending=False)
            
            st.dataframe(
                df_grouped, 
                column_config={
                    "Monto": st.column_config.NumberColumn(format="$%d")
                },
                use_container_width=True,
                hide_index=True
            )
        else:
            st.info("No hay gastos registrados este mes.")

    else:
        st.info("Aún no hay datos en la hoja 'Movimientos'. Ve a la pestaña 'Registrar'.")