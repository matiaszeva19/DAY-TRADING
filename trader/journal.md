# Bitácora de Trading — Wallet Perps (Walt MCP)

> **Regla obligatoria:** Toda operación se registra al **abrir** (con su tesis Orderflow completa y parámetros `autoClose`) y se audita al **cerrar** (contrastando contra `perps_trade_results` y `perps_list_orders`) para extraer una lección accionable que actualice `.agents/skills/walt-orderflow-trader/SKILL.md`.

## Resumen de Cuenta y Estadísticas
- **Capital inicial de referencia:** ~10–11 USDT
- **Trades cerrados:** 1 *(en este sistema; 2 en 7d contando TAO previo)*
- **Win Rate:** 0.0% (0/1)
- **PnL Neto Acumulado (USDT):** -0.10
- **Fees Acumulados (USDT):** 0.0156
- **Funding Acumulado (USDT):** +0.0006

## Registro de Operaciones

| ID | Fecha/Hora UTC (Apertura / Cierre) | Par | Side | Lev | Margen (USDT) | Entry | SL | TP | Tesis Orderflow (AMT / Cuadrante OI / L2 / EV) | Estado | Bruto (USDT) | Fees (USDT) | Funding (USDT) | Neto (USDT) | R Neto | Lección Aprendida |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| #1 | 2026-12-29 19:25 UTC / 2026-12-30 01:42 UTC | BTC-USDC | SHORT | 3x | 2.87 | 47,823.1 | 48,300.0 (fill 48,305.1) | 46,700.0 | BELOW_VAL_ACCEPTANCE (VAL 48,034), Q3/Q3 (OI 1h/4h ↑), L2 BALANCED, FP -\$147.8k, TM EV +0.258R (PASS) | CERRADA (SL) | -0.0868 | 0.0156 | +0.0006 | -0.1017 | -1.00R | `REGIME_MISMATCH`: Se entró short abajo en extensión cerca del mínimo 24h (`47,712`). 35 min después entró `BID_HEAVY` + `Q2/Q2` short covering y reclamó `VAL (48,030)`. Próxima vez: **esperar retest/rechazo en `VAL`/`POC`** antes de shortear (no vender el fondo). |
| #2 | 2027-01-01 18:50 UTC / — | HYPE-USDC | LONG | 3x | 7.80 | 73.1554 | 71.8830 | 75.8000 | ABOVE_VAH_ACCEPTANCE (+0.90%), Q1 4h, BTC BELOW_VAL_MARGINAL/BALANCED, TM EV **+0.8084R** (TP1 29.2% > SL1 20.8%, r=0.714, fee_drag 0.112R, R:R neto 2.001). Score `61/100` (`PAPER_ONLY`, aprobado manualmente por usuario). Liq `50.2746`, `0.32 HYPE`. | **ABIERTA** | — | — | — | — | — | Monitorear cierre `15m < 72.43`, `BTC < 48,945` o timeout 12h (`2027-01-02 06:50 UTC`). |
