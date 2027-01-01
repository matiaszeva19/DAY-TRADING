---
name: walt-orderflow-trader
description: Playbook operativo completo de trading disciplinado de futuros perpetuos para Wallet Perps (Walt MCP), combinando Orderflow institucional, AMT, matriz Precio x OI nativo x CVD, calendario macro, Time Machine Monte Carlo y Risk Gate estricto.
---

# Walt Orderflow Trader — Playbook Operativo

Sistema de trading intradía/swing corto para futuros perpetuos en **Wallet Perps (Walt MCP)** diseñado para cuentas pequeñas (~10–11 USDT) donde la fricción por comisiones taker (`~0.09%` por lado = `0.18%` ida y vuelta) y la disciplina de riesgo determinan la supervivencia y la esperanza matemática.

---

## 1. Conexión Walt MCP y Checklist de Arranque
- **Servidor MCP:** `https://wallettg.net/bot-relay/public-api/mcp` (Streamable HTTP, OAuth 2.1 `"Walt"`).
- Al iniciar sesión con Walt conectado, ejecutar SIEMPRE:
  1. `perps_guide` — confirmar reglas actuales de API, fees, `tick_size` y `maint_bps`.
  2. `perps_readiness` — verificar estado operativo del motor de perpetuos.
  3. `balance_get` — obtener saldo libre exacto en USDT.
  4. `perps_list_positions` — verificar posiciones abiertas y margen comprometido.
- Leer `trader/config.json` y `trader/journal.md` para conocer límites vigentes, pérdida acumulada del día (`daily_loss`) y cantidad de trades ya realizados hoy (`trades_today`).

---

## 2. Pipeline Obligatorio (Disciplina `day-trader-skill`)

Toda operación DEBE atravesar estas 8 etapas en orden estricto. Si una etapa falla, el proceso se detiene y se **espera**:

1. **Contexto / Macro (Blackout Window)**
2. **Orderflow Institucional** (`orderflow.py analyze <SYMBOL> --interval 15m`) + chequeo de `BTC`
3. **Plan de Salida ANTES de Entrar** (definir Entry, SL detrás de liquidez defendida y TP en nivel AMT/L2)
4. **Time Machine** (`orderflow.py timemachine ...`)
5. **Sizing & Risk Gate** (`orderflow.py riskcheck ...` -> debe devolver `PASS`)
6. **Opciones de Apalancamiento + Vista Previa `perps_prepare_*`**
7. **Confirmación Explícita del Usuario ("sí") -> `perps_execute_operation`**
8. **Registro y Auditoría en `trader/journal.md`**

---

## 3. Calendario Macro (Brent Donnelly / SMB Capital)

- **Blackout Window obligatorio:** NO abrir trades entre **15–30 minutos antes** ni **15 minutos después** de publicaciones **Tier-1 de EE.UU.**:
  - CPI / Core CPI
  - FOMC Rate Decision / Conferencia de Jerome Powell / Minutas FOMC
  - NFP (Non-Farm Payrolls) y tasa de desempleo
  - PCE / Core PCE
  - GDP (PIB de EE.UU.)
- Durante noticias Tier-1 el book L2 se vacía, el slippage de órdenes `market` se dispara y los stops técnicos son barridos por ruido. Esperar 15 minutos tras el dato para que el Volume Profile y el CVD muestren la dirección real.

---

## 4. Marco de Orderflow Institucional

Como Walt solo provee velas de mark price (sin volumen ni L2), el análisis de flujo se ejecuta con `.agents/skills/walt-orderflow-trader/orderflow.py` sobre datos públicos en vivo de Binance Futures (`https://fapi.binance.com`).

### 4.1 Auction Market Theory (AMT) y Volume Profile 24h
- **VAH (Value Area High)** y **VAL (Value Area Low):** límites del 70% del volumen negociado en las últimas 24h.
- **POC (Point of Control):** nivel de máximo volumen (imán de precio en mercados balanceados).
- **LVN (Low Volume Nodes):** zonas de rechazo rápido; ideales para ubicar objetivos o detectar zonas de aceleración.
- **Estados AMT:**
  - *Balance (Inside Value):* buscar reversiones en extremos (`VAL`/`VAH`) solo con absorción confirmada y objetivo hacia `POC` o extremo opuesto.
  - *Imbalance (Outside Value):* operar a favor de la ruptura únicamente tras **aceptación real** en vela `15m` cerrada (`> 0.25%` fuera de `VAH` o `VAL`).

### 4.2 Matriz de 4 Cuadrantes: Precio × Open Interest NATIVO × CVD
> **REGLA CRÍTICA:** El Open Interest se mide SIEMPRE en **moneda nativa** (`BTC`, `ETH`, `SOL`, etc., usando `sumOpenInterest`), NUNCA en USD, para eliminar la distorsión artificial causada por la variación del precio.

| Cuadrante | Precio | OI Nativo | Interpretación | Acción / Regla |
| :--- | :---: | :---: | :--- | :--- |
| **Q1** | ↑ | ↑ | **Longs nuevos agresivos** | Continuación alcista válida. **Ojo:** si `funding 8h >= +0.04%`, mercado sobrecalentado; reducir agresividad o esperar pullback a POC/VAH. |
| **Q2** | ↑ | ↓ | **Short covering / Short squeeze** | **NO perseguir longs.** El impulso es cierre de shorts, no demanda nueva; suele agotarse rápido. |
| **Q3** | ↓ | ↑ | **Shorts nuevos agresivos** | Continuación bajista válida (confirmar con CVD negativo y sin Bid Layering en contra). |
| **Q4** | ↓ | ↓ | **Liquidación / capitulación de longs** | **NO shortear el fondo.** Buscar giro alcista solo tras *OI flush* + absorción compradora + vela `15m` cerrada reclamando soporte/`VAL`. |

### 4.3 Delta, CVD y *Effort vs. Result*
- **CVD (Cumulative Volume Delta):** confirma si los participantes agresivos (market buys vs market sells) respaldan el movimiento del precio.
- **Absorción (`BUY_ABSORPTION` / `SELL_ABSORPTION`):** alto esfuerzo (volumen y delta extremos en una vela cerrada) con mínimo desplazamiento real del precio. Indica órdenes límite pasivas institucionales absorbiendo la agresión.
- **Divergencias CVD:** precio haciendo nuevo mínimo con CVD más alto (`BULLISH_DIV`) o nuevo máximo con CVD más bajo (`BEARISH_DIV`).

### 4.4 Micro-Footprint y Order Book L2
- **Micro-Footprint (`aggTrades`):** analizar los últimos 1,000 trades agrupados por nivel (`Bid x Ask`). Buscar **imbalances >= 3:1** y **Big Trades (>= \$25,000 USD)** para detectar entrada o defensa institucional.
- **Order Book L2 (100 niveles):**
  - **Layering:** acumulación pasiva significativa en **>= 3 niveles consecutivos**.
  - **Ubicación de Stops:** colocar el Stop-Loss **detrás** de muros pasivos / zonas de Layering defendidas (nunca justo delante donde es liquidez fácil).

---

## 5. Expectancy Neta y Fricción en Cuentas Chicas (Van Tharp)

En Walt las entradas son `market` (fee taker `~0.09%` por lado = `0.18%` ida y vuelta). En cuentas de ~10–11 USDT, stops demasiado ajustados destruyen la esperanza matemática por comisiones.

- **Fórmula de arrastre de comisiones:**
  $$\text{fee\_drag\_R} = \frac{2 \times \text{taker\_fee\_pct}}{\text{stop\_dist\_pct}}$$
- **Reglas obligatorias:**
  - `fee_drag_R <= 0.25` (con fee `0.09%`, exige `stop_dist_pct >= 0.72%`).
  - `R:R NETO de comisiones >= 1.5`.
  - **Bloquear cualquier micro-scalp** cuyo stop sea menor a ~0.75% o no supere el umbral de `fee_drag_R`.

---

## 6. Dos Tipos de Setup y los 4 Filtros Duros Obligatorios

### 6.1 Dos Setups Permitidos (A favor de tendencia o en rango)
- **Setup Tipo A — Ruptura + Retest (`Imbalance`):**
  - Vela `15m` cerrada `> 0.25%` fuera de `VAH` (`LONG`) o `VAL` (`SHORT`) con `Q1` / `Q3` (OI nativo ↑).
  - **Prohibido vender el fondo o comprar el techo:** evitar entrar pegado al mínimo/máximo 24h; exigir espacio libre o un **retest fallido** en `VAL`/`VAH`.
- **Setup Tipo B — Reversión en Extremo de Valor (`Balance` / Rango):**
  - Precio en el **20% superior del rango (`VAH`)** → buscar `SHORT` con **`SELL_ABSORPTION`**, divergencia CVD bajista o `Q2` agotándose contra *Ask Layering* / muro pasivo; objetivo hacia **`POC` / `VAL`**.
  - Precio en el **20% inferior del rango (`VAL`)** → buscar `LONG` con **`BUY_ABSORPTION`**, divergencia CVD alcista o `Q4` (*OI flush*) reclamando `VAL` en vela `15m` cerrada; objetivo hacia **`POC` / `VAH`**.
  - *SL:* siempre **detrás** de la liquidez/absorción defendida (respetando `fee_drag_R <= 0.25` y `R:R neto >= 1.5`).

### 6.2 Los 4 Filtros Duros Obligatorios (Aprendidos en Operaciones Reales)
Un setup (Tipo A o Tipo B) se **DESCARTA AUTOMÁTICAMENTE** si incumple cualquiera de estos 4 filtros:

1. **Filtro Anti-Trampa de Layering tras Extensión 24h:**
   - **Nunca entrar Short** justo encima de un *Bid Layering* fuerte tras una caída `> 5%` en 24h.
   - **Nunca entrar Long** justo debajo de un *Ask Layering* fuerte tras una subida `> 5%` en 24h.
2. **Filtro de Aceptación Real 15m (Anti-Failed Auction):**
   - **Para Tipo A:** exigir cierre `15m` `> 0.25%` fuera de `VAL`/`VAH`.
   - **Para Tipo B:** exigir vela `15m` cerrada confirmando rechazo/absorción en el extremo (`VAL`/`VAH`). **Nunca entrar por mechas en formación.**
3. **Filtro de Alineación con `BTC` (estructural `15m`, anti-ruido L2):**
   - Antes de operar cualquier altcoin, analizar `BTC`.
   - **No abrir Short en una altcoin** si `BTC` está en ruptura alcista estructural (`ABOVE_VAH_ACCEPTANCE` en vela `15m` cerrada + `Q1`) o `BID_HEAVY` sostenido con absorción compradora en soporte/`VAL`.
   - **No abrir Long en una altcoin** si `BTC` está en ruptura bajista estructural (`BELOW_VAL_ACCEPTANCE` en vela `15m` cerrada + `Q3`) o `ASK_HEAVY` sostenido perdiendo soporte/`VAH`.
   - *Un muro pasivo aislado de 1 segundo en L2 NO invalida por sí solo un setup si la estructura `15m` y el cuadrante OI no contradicen la dirección (documentar igual en Contra-Tesis).*
4. **Filtro de Time Machine (Monte Carlo):**
   - Descartar todo setup con `EV neto <= 0.05R` o donde `stop_first > 2.5 * target_first`.
   - **Calibración exacta de `TP`:** calcular siempre el `R:R neto` con la fórmula estricta de `riskcheck` (`net_profit / net_loss`) para no perder setups en `cuenta2` por décimas (`1.79` vs `1.80`).

---

## 7. Uso del Script CLI (`orderflow.py`)

Ubicación: `.agents/skills/walt-orderflow-trader/orderflow.py` (Python 3.8+ stdlib puro, sin dependencias externas).

```bash
# 1. Análisis Orderflow completo (AMT, OI nativo, CVD, Absorción, Footprint, L2)
python3 .agents/skills/walt-orderflow-trader/orderflow.py analyze BTC --interval 15m

# 2. Simulación Time Machine (Monte Carlo bootstrap 5,000 corridas sobre 200 velas cerradas)
python3 .agents/skills/walt-orderflow-trader/orderflow.py timemachine BTC \
  --side long --entry 95000 --stop 94000 --target 97200 \
  --interval 15m --horizon 32 --runs 5000 --fee-pct 0.0009

# 3. Compuerta de Riesgo (PASS / BLOCK leyendo trader/config.json)
python3 .agents/skills/walt-orderflow-trader/orderflow.py riskcheck \
  --balance 10.5 --margin 3.0 --leverage 3 --side long \
  --entry 95000 --stop 94000 --target 97200 --maint-bps 50 --fee-pct 0.0009
```

---

## 8. Reglas de Ejecución en Walt MCP

1. **Opciones de Apalancamiento:** Nunca elegir apalancamiento en silencio. Mostrar al usuario 2 o 3 opciones (ej. `2x`, `3x`, `5x`) con tabla comparativa: Margen, Nocional real (`margin / (1/lev + fee_pct)`), Precio de Liquidación, Ratio de Seguridad a Liquidación (`>= 2.0x`), Pérdida Neta en SL y Ganancia Neta en TP (en USDT).
2. **`autoClose` obligatorio:** Redondear SL y TP al `tick_size` exacto del contrato en Walt y validar que SL esté muy por delante de `liquidation_price`.
3. **Vista previa y confirmación:** Ejecutar `perps_prepare_*`, mostrar el resumen completo al usuario y esperar su confirmación explícita (`"sí"`). Solo entonces llamar a `perps_execute_operation` **incluyendo siempre `summary` copiado sin cambios desde `perps_prepare_*`** (campo que Walt está volviendo obligatorio).

---

## 9. Disciplina Avanzada (Integrada de Referentes Open-Source)

1. **Score Compuesto de Convicción (0–100):** *(inspirado en `ai-trading-claude`)*
   - Estructura AMT & aceptación real `15m`: **25 pts**
   - Matriz `Precio × OI Nativo × CVD`: **25 pts**
   - Micro-Footprint & Order Book L2 (incluye `spread_bps`): **20 pts**
   - Time Machine (`EV neto` & `SL/TP ratio`): **20 pts**
   - Alineación `BTC` + régimen macro/volatilidad: **10 pts**
   - **Umbrales (calibrados 2027-01-01):** `>= 75` = Setup **A+** (proponer en real) · **`65–74` = Setup B+** (mostrar con opciones `2x/3x/5x` y Contra-Tesis para decisión explícita del usuario) · **`>= 60` = Paper Trading autónomo** (hasta 2 abiertos simultáneos) · `< 60` = Descartar.

2. **Contra-Tesis Obligatoria (Bull vs. Bear):** *(inspirado en `TradingAgents`)*
   - Antes de proponer cualquier setup, redactar 1–2 líneas con el **riesgo principal en contra** y la **señal temprana de invalidación** (*qué invalidaría la tesis antes de tocar el SL*).

3. **Circuit Breaker & Cooldowns:** *(inspirado en `claude-trading-skills` + `CloddsBot`)*
   - **2 Stop-Loss consecutivos:** pausa obligatoria de **4 horas** (anti-*revenge trading*).
   - **Cooldown por símbolo:** no re-entrar al mismo par dentro de las **2 horas** posteriores a un SL.
   - **Kill Switch diario:** si pérdida acumulada `>= max_daily_loss_usd` (\$1.65), **0 trades nuevos** hasta el siguiente día UTC.

4. **Régimen de Volatilidad & Liquidez L2:** *(inspirado en `CloddsBot` + `everything-claude-trading`)*
   - `orderflow.py analyze` clasifica `ATR(14)` 15m vs mediana 24h (`LOW` / `NORMAL` / `HIGH` / `EXTREME`).
   - **`EXTREME` (`>= 2.2x` mediana):** máximo **`2x` de apalancamiento** o **ESPERAR** (evitar barridos de stop).
   - **`spread_bps > 10`:** advertencia de libro delgado; evitar órdenes `market` con slippage elevado.

5. **Exit Manager (Timeout de Posición):** *(inspirado en `claude-trading-skills`)*
   - En Walt el funding es **horario**. Si una posición abierta lleva **> 12 horas** (`48` velas `15m`) estancada sin avanzar al menos `+0.5R`, evaluar cierre o ajuste manual.

---

## 10. Post-Mortem y Aprendizaje Continuo

Al cerrarse una posición (por TP, SL o cierre manual):
1. Consultar `perps_trade_results` y `perps_list_orders` para obtener precios exactos de ejecución, fees y funding reales.
2. Registrar el cierre completo en `trader/journal.md` clasificando el resultado (*Signal Postmortem*):
   - `TRUE_POSITIVE` (tesis y ejecución correctas)
   - `FALSE_POSITIVE` (señal fallida pese a cumplir filtros)
   - `REGIME_MISMATCH` (cambio de régimen BTC/macro/volatilidad)
   - `FEE_DRAG` (la fricción erosionó la ventaja)
   - `EXECUTION_SLIPPAGE` (slippage o spread anormal)
3. Actualizar esta sección de **Lecciones Aprendidas** en `SKILL.md`.

### Lecciones Aprendidas (Registro Vivo)
- *(2027-01-01)* **Calibración anti-ruido L2 y muestra Paper Trading:** Muros L2 instantáneos de 1 segundo en `BTC` bloquearon falsamente setups con `EV` positivo (`NEAR LONG +0.51R`, `ETH LONG +0.25R`, `MU SHORT +0.55R`). Se ajustó el Filtro #3 a alineación **estructural `15m`** (aceptación `VAH`/`VAL` + cuadrante OI), se bajó el umbral de **Paper Trading** a **`Score >= 60`** (hasta 2 abiertos simultáneos), se habilitó mostrar setups **`B+` (`>= 65`)** con opciones `2x/3x/5x` para decisión del usuario, y se exige calibrar el `TP` con la fórmula exacta de `riskcheck` (`net_profit / net_loss`) para no perder trades en `cuenta2` por `1.79` vs `1.80`.
- *(2026-12-30)* **No vender el fondo / Preferir retest de `VAL`/`VAH`:** En `BTC-USDC SHORT #1` (`47,823.1 -> SL 48,305.1`, neto `-0.1017 USDT` / `-1.00R`, `REGIME_MISMATCH`), aunque había `BELOW_VAL_ACCEPTANCE` y `Q3/Q3`, el precio ya estaba pegado al mínimo 24h (`47,712`). En `35` min giró a `BID_HEAVY` + `Q2/Q2` short covering y reclamó `VAL`. **Mejora:** exigir que la ruptura tenga espacio o esperar un **retest fallido en `VAL`/`VAH`** antes de entrar. Además, los Shorts en Walt **cobran** funding positivo (`+0.000626 USDT` en 6h).
- *(2026-12-29)* **Walt API (`perps_execute_operation`):** Pasar SIEMPRE el campo `summary` exactamente igual al devuelto por `perps_prepare_*`; Walt emitió `summary_will_be_required` indicando que pronto rechazará ejecuciones sin ese campo.
- *(Las 4 reglas duras de la Sección 6 provienen de operaciones reales previas; las nuevas lecciones de futuras operaciones se agregarán aquí con fecha y contexto.)*

