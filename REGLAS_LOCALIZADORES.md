# Reglas de Priorización de Localizadores Móviles

Cuando analices un archivo XML (`pantalla_actual.xml`) o el árbol de elementos de Appium, entrega siempre los localizadores de los elementos interactivos (botones, inputs, switches y textos clicables) siguiendo este orden estricto de prioridad:

1. **Accessibility ID** (`content-desc` en Android / `name` o `label` en iOS): úsalo siempre que exista y no contenga datos dinámicos (montos, fechas o nombres de usuario).
2. **ID nativo** (`resource-id` en Android / `name` único en iOS): segunda opción si no hay `accessibility id`.
3. **Selectores nativos** (`UiAutomator` en Android / `Predicate String` o `Class Chain` en iOS): úsalos cuando debas combinar clase y texto fijo.
4. **XPath relativo anclado**: último recurso. Está prohibido usar índices posicionales (`[1]`, `[2]`) o rutas absolutas (`/hierarchy/...`). Ancla siempre a un atributo estable, por ejemplo: `//android.widget.Button[@text='Continuar']`.

## Formato de salida esperado

Para cada elemento relevante en pantalla, devuelve:

- **Nombre descriptivo del elemento**
- **Estrategia ganadora y valor**
- **Código listo para Python (Appium)** y **XPath alternativo** por si falla
