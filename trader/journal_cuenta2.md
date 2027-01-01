# Bitácora de Trading — `cuenta2` (Wallet Perps · Walt MCP)

> **Perfil:** `cuenta2` (`LOCAL_0000000002`) — Crecimiento agresivo controlado (capital inicial **`23.35 USDT`**).  
> **Regla obligatoria:** Toda operación se registra al **abrir** (tesis Orderflow + `autoClose` + Score) y se audita al **cerrar** contra `perps_trade_results` y `perps_list_orders` con taxonomía Post-Mortem (`TRUE_POSITIVE` / `FALSE_POSITIVE` / `REGIME_MISMATCH` / `FEE_DRAG` / `EXECUTION_SLIPPAGE`).

## Resumen de Cuenta y Estadísticas
- **Capital inicial de referencia:** 23.35 USDT
- **Trades cerrados:** 0
- **Win Rate:** N/A
- **PnL Neto Acumulado (USDT):** 0.00
- **Fees Acumulados (USDT):** 0.00
- **Funding Acumulado (USDT):** 0.00

## Registro de Operaciones

| ID | Fecha/Hora UTC (Apertura / Cierre) | Par | Side | Lev | Margen (USDT) | Entry | SL | TP | Tesis Orderflow (AMT / OI / L2 / Score / EV) | Estado | Bruto (USDT) | Fees (USDT) | Funding (USDT) | Neto (USDT) | R Neto | Post-Mortem / Lección |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| #1 | 2027-01-01 18:50 UTC / — | HYPE-USDC | LONG | 3x | 9.02 | 73.1573 | 71.8830 | 75.8000 | ABOVE_VAH_ACCEPTANCE (+0.90%), Q1 4h, BTC BELOW_VAL_MARGINAL/BALANCED, TM EV **+0.8084R** (TP1 29.2% > SL1 20.8%, r=0.714, fee_drag 0.112R, R:R neto 2.001). Score `61/100` (`PAPER_ONLY`, aprobado manualmente por usuario). Liq `50.2746`, `0.37 HYPE`. | **ABIERTA** | — | — | — | — | — | Monitorear cierre `15m < 72.43`, `BTC < 48,945` o timeout 12h (`2027-01-02 06:50 UTC`). |
