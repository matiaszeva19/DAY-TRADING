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
- **Reglas duras:** `Score >= 60/100` (hasta **2 trades simultáneos** abiertos para acelerar la muestra de 30 trades), 4 filtros duros calibrados (`BTC` estructural `15m`), `EV neto > 0.05R`, `SL/TP <= 2.5x`, `fee_drag_R <= 0.25R`, `R:R neto >= 1.5`, Cooldown 2h por par, Pausa 4h tras 2 SLs seguidos.

## KPIs Acumulados
- **Trades cerrados:** 1 / 30 (objetivo de validación)
- **Win Rate:** 0.0% (0/1)
- **Capital virtual actual:** 98.56 USDT
- **PnL Neto Simulado (USDT):** -1.44
- **Fees Simulados Totales (USDT):** 0.1777
- **Expectancy Neta (R):** -1.00R
- **Max Drawdown (%):** 1.44%

## Registro de Operaciones Simuladas

| ID | Fecha/Hora UTC (Apertura / Cierre) | Par | Side | Lev | Margen (USDT) | Nocional (USDT) | Entry | SL | TP | Score | Tesis Orderflow / Contra-Tesis | Estado | Bruto (USDT) | Fees (USDT) | Neto (USDT) | R Neto | Post-Mortem / Lección |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| #1 | 2026-12-30 11:01 UTC / 2026-12-30 17:30 UTC | ETH-USDC | LONG | 3x | 33.00 | 98.73 | 1,582.21 | 1,562.00 | 1,625.00 | 82/100 | **A+ Tipo A:** ABOVE_VAH_ACCEPTANCE (+1.07%), Q1/Q1 (OI 4h +2.68%), CVD ↑ 1h/4h/24h, BTC BID_HEAVY, TM EV +0.146R (PASS). *Contra-tesis:* pegado a high_24h (1,583.98) y \$611k ask layering. Inv.: cierre 15m < 1,562.5. | CERRADA (SL) | -1.2611 | 0.1777 | -1.4388 | -1.00R | `FALSE_POSITIVE` / `REGIME_MISMATCH`: Se cumplió la Contra-Tesis — entrada pegada a `high_24h` + `\$611k` ask layering; 30 min después `BTC` giró a `ASK_HEAVY` (`-\$599k`/`-\$1.15M`) y `ETH` perdió `VAH`, tocando SL `1,562` (luego cayó a `1,548`). **Lección:** no abrir Tipo A pegado a `high_24h`/`low_24h` sin retest. |
| #2 | 2027-01-01 18:48 UTC / — | HYPE-USDC | LONG | 3x | 32.50 | 97.24 | 73.0567 | 71.8830 | 75.8000 | 61/100 | **PAPER_ONLY Tipo A:** ABOVE_VAH_ACCEPTANCE (+0.90%), Q1 4h, BTC BELOW_VAL_MARGINAL/BALANCED, TM EV **+0.8084R** (TP1 29.2% > SL1 20.8%, r=0.714, fee_drag 0.112R, R:R neto 2.001). *Contra-tesis:* +4.49% 24h, Q3 1h, CVD 1h -81.1k, delta -\$33.7k. Inv.: cierre 15m < 72.43 o BTC < 48,945. | **ABIERTA** | — | 0.1750 *(est.)* | — | — | SL neto `-\$1.74` / TP neto `+\$3.48` (`timeout 12h`: 2027-01-02 06:48 UTC). |
