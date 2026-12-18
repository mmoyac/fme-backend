# Spec Delta

## Purpose

Indica qué hay que producir para una fecha, a partir de la demanda comprometida en pre-ventas a clientes y del stock disponible en el local de producción, calcula los insumos que faltan y genera las órdenes de producción correspondientes.

## ADDED Requirements

### Requirement: Local de producción del tenant
Cada tenant con `preventa_clientes` SHALL tener configurado un local de producción, que es donde se producen las pre-ventas y donde se descuentan los insumos de las OP generadas desde el plan.

#### Scenario: Plan sin local de producción
- **WHEN** se consulta el plan de producción y el tenant no tiene local de producción configurado
- **THEN** el sistema responde con un error indicando que falta configurarlo

### Requirement: Consolidar demanda por fecha
Para una fecha de compromiso, el sistema SHALL sumar por producto las cantidades de las pre-ventas en `PREVENTA` del tenant, y mostrar el detalle por local de retiro y la hora de corte de esa fecha junto con si ya pasó.

#### Scenario: Plan de mañana
- **WHEN** hay tres pre-ventas para mañana con 10, 5 y 8 unidades del producto A
- **THEN** el plan muestra 23 unidades de A, con el desglose por local de retiro

#### Scenario: Pre-ventas canceladas
- **WHEN** una de las pre-ventas de esa fecha está `CANCELADO`
- **THEN** sus cantidades no se suman

### Requirement: Calcular cantidad a producir
Por producto, el sistema SHALL calcular la cantidad sugerida a producir como el máximo entre 0 y la demanda menos el stock disponible en el local de producción. El usuario SHALL poder ajustar esa cantidad antes de generar las OP.

#### Scenario: Con stock parcial
- **WHEN** la demanda de A es 23 y el local de producción tiene 5
- **THEN** la cantidad sugerida a producir es 18

#### Scenario: Stock suficiente
- **WHEN** el stock disponible cubre la demanda
- **THEN** la cantidad sugerida es 0 y el producto se muestra como cubierto

#### Scenario: Producto sin receta activa
- **WHEN** un producto con demanda no tiene receta activa
- **THEN** el plan lo muestra con una advertencia y no lo incluye en la generación de OP

### Requirement: Faltante de insumos
El sistema SHALL calcular, según la receta activa de cada producto, los insumos necesarios para las cantidades a producir, compararlos con el stock del local de producción y mostrar requerido, disponible y faltante por insumo. Los ingredientes operacionales (que no descuentan stock) se excluyen.

#### Scenario: Insumo insuficiente
- **WHEN** producir 18 unidades de A requiere 9 kg de harina y hay 6 kg en el local de producción
- **THEN** el plan muestra harina con requerido 9, disponible 6 y faltante 3

#### Scenario: Insumo compartido
- **WHEN** dos productos del plan usan el mismo insumo
- **THEN** el requerido del insumo es la suma de ambos

### Requirement: Generar órdenes de producción desde el plan
El sistema SHALL generar una OP en estado `PLANIFICADA` en el local de producción, con fecha programada igual a la fecha del plan, con un detalle por cada producto con cantidad a producir > 0. Las pre-ventas consideradas quedan vinculadas a la OP y pasan a `EN_PREPARACION`.

#### Scenario: Generar OP
- **WHEN** el usuario confirma el plan de mañana con A=18 y B=12
- **THEN** se crea una OP planificada con esos dos detalles, y las pre-ventas de mañana pasan a `EN_PREPARACION` vinculadas a ella

#### Scenario: Pre-ventas cubiertas solo con stock
- **WHEN** todas las cantidades sugeridas son 0
- **THEN** no se crea OP y las pre-ventas pasan directo a `LISTO`

### Requirement: Pre-ventas posteriores a la generación
Si después de generar las OP de una fecha se agregan o modifican pre-ventas de esa fecha, el plan SHALL mostrar solo la demanda nueva (pre-ventas aún en `PREVENTA`) y permitir generar una OP adicional por esa diferencia.

#### Scenario: Pre-venta agregada por el administrador después del corte
- **WHEN** ya existe la OP de mañana y un administrador crea una nueva pre-venta para mañana
- **THEN** el plan de mañana muestra solo esa demanda pendiente y permite generar una OP adicional

### Requirement: Finalizar OP actualiza las pre-ventas
Al finalizar una OP vinculada a pre-ventas, el sistema SHALL pasar a `LISTO` cada pre-venta vinculada cuyas OP estén todas finalizadas. Si la OP se elimina antes de finalizarse, sus pre-ventas vuelven a `PREVENTA`.

#### Scenario: OP finalizada
- **WHEN** el rol de producción finaliza la OP de mañana
- **THEN** las pre-ventas vinculadas pasan a `LISTO`

#### Scenario: OP eliminada
- **WHEN** se elimina una OP planificada vinculada a pre-ventas
- **THEN** esas pre-ventas vuelven a `PREVENTA` y reaparecen como demanda en el plan
