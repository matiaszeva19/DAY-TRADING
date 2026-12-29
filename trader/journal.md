# Bitácora de Trading — Wallet Perps (Walt MCP)

> **Regla obligatoria:** Toda operación se registra al **abrir** (con su tesis Orderflow completa y parámetros `autoClose`) y se audita al **cerrar** (contrastando contra `perps_trade_results` y `perps_list_orders`) para extraer una lección accionable que actualice `.agents/skills/walt-orderflow-trader/SKILL.md`.

## Resumen de Cuenta y Estadísticas
- **Capital inicial de referencia:** ~10–11 USDT
- **Trades cerrados:** 0
- **Win Rate:** N/A
- **PnL Neto Acumulado (USDT):** 0.00
- **Fees Acumulados (USDT):** 0.00
- **Funding Acumulado (USDT):** 0.00

## Registro de Operaciones

| ID | Fecha/Hora UTC (Apertura / Cierre) | Par | Side | Lev | Margen (USDT) | Entry | SL | TP | Tesis Orderflow (AMT / Cuadrante OI / L2 / EV) | Estado | Bruto (USDT) | Fees (USDT) | Funding (USDT) | Neto (USDT) | R Neto | Lección Aprendida |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| #1 | 2026-12-29 19:25 UTC / — | BTC-USDC | SHORT | 3x | 2.87 | 47,823.1 | 48,300.0 | 46,700.0 | BELOW_VAL_ACCEPTANCE (VAL 48,034), Q3/Q3 (OI 1h/4h ↑), L2 BALANCED, FP -\$147.8k, TM EV +0.258R (PASS) | ABIERTA | — | 0.0077 (entry) | 0.0000 | — | — | Posición abierta con autoClose confirmado (Liq: 63,010.94). |
