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
| #1 | 2026-12-30 11:01 UTC / — | ETH-USDC | LONG | 3x | 33.00 | 98.73 | 1,582.21 | 1,562.00 | 1,625.00 | 82/100 | **A+ Tipo A:** ABOVE_VAH_ACCEPTANCE (+1.07%), Q1/Q1 (OI 4h +2.68%), CVD ↑ 1h/4h/24h, BTC BID_HEAVY, TM EV +0.146R (PASS). *Contra-tesis:* pegado a high_24h (1,583.98) y \$611k ask layering. Inv.: cierre 15m < 1,562.5. | ABIERTA | — | 0.0889 (entry) | — | — | Paper Trade #1 abierto autónomamente (1R neto = \$1.44, TP neto = +\$2.49 / +1.73R). |
