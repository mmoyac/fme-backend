# Spec Delta: caja-chica

## Purpose

Lleva el fondo de caja chica de cada local: cuánto se le cargó, qué se pagó con él
(compras con boleta) y cuánto queda, y entrega la rendición por período para reponerlo.

## ADDED Requirements

### Requirement: Caja chica por local

El sistema SHALL permitir al administrador crear una caja chica para un local de su
tenant, con un nombre y un monto de fondo asignado de referencia. Cada local SHALL tener
como máximo una caja chica. Una caja chica se puede desactivar; desactivada no acepta
compras ni cargas, pero conserva su historial.

#### Scenario: Crear caja chica

- **WHEN** el admin crea la caja chica "Caja chica Lampa" para el local Lampa con fondo asignado $100.000
- **THEN** el sistema la crea con saldo $0 y la lista entre las cajas chicas del tenant

#### Scenario: Segunda caja chica para el mismo local

- **WHEN** el admin intenta crear otra caja chica para el local Lampa
- **THEN** el sistema responde `400` "El local ya tiene una caja chica" y no crea nada

#### Scenario: Caja chica de otro tenant

- **WHEN** un usuario consulta o mueve una caja chica cuyo local pertenece a otro tenant
- **THEN** el sistema responde `404` y no expone datos

#### Scenario: Usuario sin rol admin

- **WHEN** un usuario que no es admin intenta crear, editar o desactivar una caja chica
- **THEN** el sistema responde `403`

### Requirement: Cargas y ajustes del fondo

El sistema SHALL permitir al administrador registrar en una caja chica activa una
**carga** (fondo inicial o reposición, monto positivo) o un **ajuste** (monto positivo o
negativo, con motivo obligatorio). Cada movimiento guarda fecha, monto, descripción y el
usuario que lo registró. Un movimiento de carga o ajuste se puede anular con motivo; uno
anulado deja de contar en el saldo y sigue visible.

#### Scenario: Registrar reposición

- **WHEN** el admin registra una carga de $80.000 con descripción "Reposición rendición 1-15 dic"
- **THEN** el saldo de la caja chica aumenta en $80.000

#### Scenario: Ajuste sin motivo

- **WHEN** el admin registra un ajuste de -$1.500 sin motivo
- **THEN** el sistema responde `400` y no registra nada

#### Scenario: Anular carga

- **WHEN** el admin anula una carga de $80.000 indicando "Digitada dos veces"
- **THEN** el saldo baja en $80.000 y la carga aparece anulada con el motivo

#### Scenario: Caja chica desactivada

- **WHEN** se intenta registrar una carga en una caja chica desactivada
- **THEN** el sistema responde `400` "La caja chica está desactivada"

### Requirement: Saldo calculado

El saldo de una caja chica SHALL calcularse como la suma de cargas y ajustes vigentes
menos el total de las compras con boleta pagadas con ella. El saldo puede quedar
negativo; en ese caso el sistema SHALL informarlo como alerta sin bloquear el registro.

#### Scenario: Saldo tras una compra

- **WHEN** una caja chica con saldo $100.000 paga una compra con boleta de $23.990
- **THEN** su saldo pasa a $76.010

#### Scenario: Saldo negativo

- **WHEN** una caja chica con saldo $10.000 paga una compra con boleta de $15.000
- **THEN** la compra se registra, el saldo queda en -$5.000 y la caja chica se muestra con alerta "Saldo negativo"

#### Scenario: Compra corregida

- **WHEN** una compra con boleta de $23.990 se corrige a $21.990
- **THEN** el saldo de su caja chica aumenta en $2.000

### Requirement: Rendición por período

El sistema SHALL entregar, para una caja chica y un rango de fechas, el saldo inicial,
los movimientos del período en orden cronológico (cargas, ajustes y compras con
proveedor, número de boleta y total), los totales por tipo y el saldo final. La misma
información SHALL exportarse a `.xlsx` con una hoja de movimientos y una hoja con el
detalle de productos de las compras.

#### Scenario: Rendición de la quincena

- **WHEN** el admin pide la rendición de la caja chica Lampa del 1 al 15 de diciembre
- **THEN** ve el saldo al 30 de noviembre, cada movimiento de esos días, el total gastado en compras y el saldo al 15 de diciembre

#### Scenario: Exportar rendición

- **WHEN** el admin exporta esa rendición
- **THEN** descarga `rendicion_caja_chica_<local>_<desde>_<hasta>.xlsx` con las hojas "Movimientos" y "Detalle compras", montos en pesos chilenos

#### Scenario: Movimientos anulados en la rendición

- **WHEN** en el período hay una carga anulada
- **THEN** aparece marcada como anulada y no suma en los totales ni en el saldo
