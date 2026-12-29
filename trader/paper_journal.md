# Bitácora de Paper Trading (Simulación Autónoma)

> **Propósito:** Probar la esperanza matemática real del sistema (**`orderflow-analyst` → `risk-judge` → `timemachine` → `riskcheck`**) de forma **100% autónoma y sin arriesgar dinero real**, incluyendo comisiones taker reales de Walt (`0.09%` por lado = `0.18%` ida y vuelta) y evaluación Post-Mortem.  
> **Criterio de validación (muestra mínima: 30 trades cerrados):**
> - Expectancy neta promedio `> +0.15R`
> - Profit Factor neto `> 1.30`
> - Max Drawdown `< 15%`
> - Cero violaciones a los 4 filtros duros o `fee_drag_R > 0.25R`

## Configuración Simulada
- **Capital virtual inicial:** `100.00 USDT` *(permite medir `%` y `R` de forma limpia sin distorsión por redondeo)*
- **Riesgo máx. por trade virtual:** `2.0%` (`2.00 USDT` si hay stop) — apalancamiento simulado `3x` (aislado, `autoClose` obligatorio)
- **Fee taker simulado:** `0.09%` por lado (`0.18%` ida y vuelta) sobre el nocional real (`margin / (1/lev + fee_pct)`)
- **Reglas duras:** Idénticas a `SKILL.md` (`Score >= 75/100`, 4 filtros duros, `EV neto > 0.05R`, `SL/TP <= 2.5x`, `R:R neto >= 1.5`, Cooldown 2h por par, Pausa 4h tras 2 SLs seguidos).

## KPIs Acumulados
- **Trades cerrados:** 0 / 30 (objetivo de validación)
- **Win Rate:** N/A
- **Capital virtual actual:** 100.00 USDT
- **PnL Neto Simulado (USDT):** 0.00
- **Fees Simulados Totales (USDT):** 0.00
- **Expectancy Neta (R):** N/A
- **Max Drawdown (%):** 0.00%

## Registro de Operaciones Simuladas

| ID | Fecha/Hora UTC (Apertura / Cierre) | Par | Side | Lev | Margen (USDT) | Nocional (USDT) | Entry | SL | TP | Score | Tesis Orderflow / Contra-Tesis | Estado | Bruto (USDT) | Fees (USDT) | Neto (USDT) | R Neto | Post-Mortem / Lección |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| — | — | — | — | — | — | — | — | — | — | — | *Esperando el primer setup A+ (Score >= 75/100) para abrir el Trade #1 simulado* | — | — | — | — | — | — |
