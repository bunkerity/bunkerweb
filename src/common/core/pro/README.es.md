El complemento Pro agrupa características avanzadas y mejoras para implementaciones empresariales de BunkerWeb. Desbloquea capacidades adicionales, complementos premium y funcionalidades extendidas que complementan la plataforma principal de BunkerWeb. Ofrece seguridad, rendimiento y opciones de gestión mejoradas para implementaciones de nivel empresarial.

**Cómo funciona:**

1.  Con una clave de licencia Pro válida, BunkerWeb se conecta al servidor de la API Pro para validar su suscripción.
2.  Una vez autenticado, el complemento descarga e instala automáticamente los complementos y extensiones exclusivos de Pro.
3.  Su estado Pro se verifica periódicamente para garantizar el acceso continuo a las funciones premium.
4.  Los complementos premium se integran sin problemas con su configuración existente de BunkerWeb.
5.  Todas las funciones Pro funcionan en armonía con el núcleo de código abierto, mejorando en lugar de reemplazar la funcionalidad.

!!! success "Beneficios clave"

      1. **Extensiones Premium:** Acceso a complementos y características exclusivas no disponibles en la edición comunitaria.
      2. **Rendimiento Mejorado:** Configuraciones optimizadas y mecanismos de almacenamiento en caché avanzados.
      3. **Soporte Empresarial:** Asistencia prioritaria y canales de soporte dedicados.
      4. **Integración Perfecta:** Las características Pro funcionan junto con las características comunitarias sin conflictos de configuración.
      5. **Actualizaciones Automáticas:** Los complementos premium se descargan y se mantienen actualizados automáticamente.

### Cómo usar

Siga estos pasos para configurar y usar las características Pro:

1.  **Obtenga una clave de licencia:** Inicie una prueba gratuita de 30 días o compre una licencia Pro en el [Panel de BunkerWeb](https://panel.bunkerweb.io/store/bunkerweb-pro?language=spanish&utm_campaign=self&utm_source=doc) ([guía paso a paso](index.md#pro-version)).
2.  **Configure su clave de licencia:** Use el ajuste `PRO_LICENSE_KEY` para configurar su licencia.
3.  **Deje que BunkerWeb se encargue del resto:** Una vez configurado con una licencia válida, los complementos Pro se descargan y activan automáticamente.
4.  **Supervise su estado Pro:** Verifique los indicadores de salud en la [interfaz de usuario web](web-ui.md) para confirmar el estado de su suscripción Pro.

### Ajustes de Configuración

| Ajuste            | Valor por defecto | Contexto | Múltiple | Descripción                                                                             |
| ----------------- | ----------------- | -------- | -------- | --------------------------------------------------------------------------------------- |
| `PRO_LICENSE_KEY` |                   | global   | no       | **Clave de Licencia Pro:** Su clave de licencia de BunkerWeb Pro para la autenticación. |

!!! tip "Gestión de Licencias"
    Su licencia Pro está vinculada a su entorno de implementación específico. Si necesita transferir su licencia o tiene preguntas sobre su suscripción, póngase en contacto con el soporte a través del [Panel de BunkerWeb](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc).

!!! info "Características Pro"
    Las características Pro específicas disponibles pueden evolucionar con el tiempo a medida que se agregan nuevas capacidades. El complemento Pro se encarga automáticamente de la instalación y configuración de todas las características disponibles.

!!! warning "Requisitos de Red"
    El complemento Pro requiere acceso a Internet de salida para conectarse a la API de BunkerWeb para la verificación de la licencia y para descargar los complementos premium. Asegúrese de que su firewall permita conexiones a `api.bunkerweb.io` en el puerto 443 (HTTPS). Para los complementos de vista previa, el planificador también necesita acceso HTTPS a `assets.bunkerity.com` para descargar el archivo de la versión correspondiente.

### Preguntas Frecuentes

**P: ¿Qué sucede si mi licencia Pro expira?**

**R:** Si su licencia Pro expira, se desactivará el acceso a las características y complementos premium. Sin embargo, su instalación de BunkerWeb seguirá funcionando con todas las características de la edición comunitaria intactas. Para recuperar el acceso a las características Pro, simplemente renueve su licencia.

**P: ¿Las características Pro interrumpirán mi configuración existente?**

**R:** No, las características Pro están diseñadas para integrarse sin problemas con su configuración actual de BunkerWeb. Mejoran la funcionalidad sin alterar ni interferir con su configuración existente, garantizando una experiencia fluida y confiable.

**P: ¿Puedo probar las características Pro antes de comprometerme a una compra?**

**R:** ¡Absolutamente! BunkerWeb ofrece dos planes Pro para satisfacer sus necesidades:

- **BunkerWeb PRO Standard:** Acceso completo a las características Pro sin soporte técnico.
- **BunkerWeb PRO Enterprise:** Acceso completo a las características Pro con soporte técnico dedicado.

Puede explorar las características Pro con una prueba gratuita de 30 días. Iníciela desde el [Panel de BunkerWeb](https://panel.bunkerweb.io/store/bunkerweb-pro?language=spanish&utm_campaign=self&utm_source=doc) y obtenga más información sobre las opciones de precios flexibles basadas en el número de servicios protegidos por BunkerWeb PRO: pida un plan y mantenga **Free 30 Days Trial** como método de pago al finalizar la compra ([guía paso a paso](index.md#pro-version)).
