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
