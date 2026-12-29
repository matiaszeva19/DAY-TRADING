# AGENTS.md — Reglas Permanentes del Repositorio DAY-TRADING

Este repositorio aloja el sistema de trading disciplinado de futuros perpetuos para **Wallet Perps (Walt MCP)**. Toda sesión futura DEBE cumplir estrictamente estas reglas sin excepción.

## 1. Lectura Obligatoria al Inicio de Cada Sesión
Antes de analizar el mercado, proponer setups o responder sobre operaciones, lee SIEMPRE estos tres archivos:
1. `.agents/skills/walt-orderflow-trader/SKILL.md` (playbook operativo completo y filtros duros).
2. `trader/config.json` (límites vigentes de riesgo y capital).
3. `trader/journal.md` (historial de trades, pérdida acumulada del día, conteo de trades de hoy y lecciones aprendidas).

## 2. Verificación Obligatoria de Walt MCP
- Servidor MCP objetivo: `https://wallettg.net/bot-relay/public-api/mcp` (Streamable HTTP, OAuth 2.1 `"Walt"`).
- Si Walt MCP no está conectado en la sesión actual, informa al usuario inmediatamente y guíalo para autenticarlo.
- Apenas Walt MCP esté activo, ejecuta siempre antes de operar:
  1. `perps_guide`
  2. `perps_readiness`
  3. `balance_get`
  4. `perps_list_positions`

## 3. Pipeline Obligatorio (No Saltar Ningún Paso)
Ninguna propuesta de trade es válida si no completa el pipeline en orden:
`Contexto/Macro -> Orderflow (orderflow.py analyze) -> Plan de salida (SL/TP ANTES de entrar) -> Time Machine (orderflow.py timemachine) -> Sizing & Risk Gate (orderflow.py riskcheck = PASS) -> Confirmación explícita -> Ejecución en Walt -> Journal`.

## 4. Reglas Innegociables de Ejecución
1. **Nunca elegir apalancamiento en silencio:** presenta SIEMPRE 2 o 3 opciones de apalancamiento (por ejemplo `2x`, `3x`, `5x`) mostrando para cada una: margen, nocional real en Walt, precio y distancia estimada a liquidación, y pérdida/ganancia **neta de comisiones** en USDT.
2. **Siempre incluir `autoClose` (SL + TP):** toda apertura debe llevar Stop-Loss y Take-Profit redondeados al `tick_size` del contrato y validados contra `liquidation_price` (distancia a liquidación >= `min_liq_safety_ratio` × distancia al Stop).
3. **Confirmación explícita obligatoria:** NUNCA ejecutes `perps_execute_operation` sin antes:
   - Mostrar la vista previa exacta devuelta por `perps_prepare_*`.
   - Recibir la confirmación explícita del usuario (`"sí"` / `"si"`).
4. **Cero micro-scalps destructivos:** bloquea cualquier trade con `fee_drag_R > 0.25` o `R:R NETO < 1.5`.
5. **Respeto absoluto a los 4 filtros duros:** si un setup falla cualquiera de los 4 filtros duros de `SKILL.md` o `riskcheck` devuelve `BLOCK`, la decisión obligatoria es **NO OPERAR / ESPERAR**.

## 5. Auditoría Post-Trade y Aprendizaje Continuo
Al cerrar cualquier operación:
1. Audita los números reales con `perps_trade_results` y `perps_list_orders`.
2. Actualiza `trader/journal.md` con resultado bruto, fees, funding, resultado neto, R neto y lección aprendida.
3. Si surgió un patrón nuevo (qué funcionó bien o qué falló), incorpora la mejora concreta en `.agents/skills/walt-orderflow-trader/SKILL.md`.
