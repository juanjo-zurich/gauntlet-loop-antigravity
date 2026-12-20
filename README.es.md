# Gauntlet Loop para Google Antigravity

[🇬🇧 Read in English](README.md) | 🇪🇸 **Español**

Edición adaptada y endurecida de la skill **Gauntlet Loop** para Google Antigravity. Convierte cualquier objetivo en un prompt breve y listo para usar que fija un referente real verificable, prepara un arnés de evidencia antes de la ronda 1, coordina subagentes Constructor y Crítico independiente con contexto limpio, garantiza **comparaciones A/B realmente a ciegas (un archivo o lotes multivista)**, protege frente a regresiones silenciosas, limita las rondas con entrega ordenada para revisión humana y cierra con una puerta de integración y un informe HTML autocontenido.

> **Créditos:** La técnica *Gauntlet Loop* es de [Matt Shumer](https://github.com/mshumer) ([Claude of Duty](https://github.com/mshumer/Claude-of-Duty)). El empaquetado original como skill para Claude Code es de Jay E en [RoboNuggets](https://robonuggets.com) ([`robonuggets/gauntlet-loop`](https://github.com/robonuggets/gauntlet-loop)). Licencia **CC BY 4.0**.

## Qué cambia respecto al original

| Aspecto | Original (`robonuggets/gauntlet-loop`) | Edición Antigravity (este repo) |
|---|---|---|
| Orquestación | `/loop` y `ultracode` de Claude Code | `invoke_subagent` nativo con ejecución **secuencial de propietario único** o **workspaces aislados** (combinable con `/goal`) |
| Modos de trabajo | Solo desde cero | **Desde cero** y **pulido sobre MVP (v1 → v2)** con reglas innegociables de marca y brief |
| Referente y evidencia | Se da por accesible | **Pre-flight fetch obligatorio** + **arnés de evidencia previo** para capturas o benchmarks idénticos |
| Comparación a ciegas | Solo instrucción en el prompt | [`scripts/blind_pair.py`](skills/gauntlet-loop/scripts/blind_pair.py) copia los bytes a `option_A` / `option_B` neutros (uno o varios archivos) con manifiesto sellado |
| Protección antirregresión | Ninguna | **Guardia antirregresión ciega** (`--mode regression`) que compara `Ronda N` frente al mejor candidato acumulado |
| Disciplina de modelos | Sin especificar | Modelos ligeros (`flash`) solo para captura o apoyo; **el crítico nunca por debajo del constructor** |
| Freno de coste y cierre | Sin límite por defecto | **Tope de 5 rondas por pieza**, **detección de estancamiento** (2 fallos iguales seguidos) y entrega del mejor candidato para validación humana |
| Revisión visual y conjunto | Solo pieza a pieza | **Puerta final de integración** + informe HTML **`report`** actualizable en vivo (`reveal --update-report`, `skipped_invalid` visible, pendientes ocultos) |
| Estándar y evals | Markdown manual | Frontmatter **`agentskills.io` 2026** + `evals/gauntlet-loop/` (`evals.json`, `trigger_evals.json`, `checks.py`) |
| Instalación | Copia manual de carpetas | Instalador [`install.sh`](install.sh) idempotente y sin dependencias (macOS Bash 3.2+ y Linux) |

## Instalación

### Instalación global (recomendada — disponible en todos tus proyectos)

```bash
curl -fsSL https://raw.githubusercontent.com/juanjo-zurich/gauntlet-loop-antigravity/main/install.sh | bash
```

Se instala en `~/.gemini/config/skills/gauntlet-loop` (configurable con `ANTIGRAVITY_SKILLS_DIR`).

### Instalación en un proyecto concreto

```bash
curl -fsSL https://raw.githubusercontent.com/juanjo-zurich/gauntlet-loop-antigravity/main/install.sh | bash -s -- --workspace .
```

Se instala en `<proyecto>/.agents/skills/gauntlet-loop`.

### Clonar e instalar en local

```bash
git clone https://github.com/juanjo-zurich/gauntlet-loop-antigravity.git
cd gauntlet-loop-antigravity
./install.sh
```

### Opciones del instalador

| Opción | Descripción |
|---|---|
| `--global` | Instala de forma global en `~/.gemini/config/skills/gauntlet-loop` (por defecto) |
| `--workspace <ruta>` | Instala en `<ruta>/.agents/skills/gauntlet-loop` |
| `--dest <ruta>` | Instala en `<ruta>/gauntlet-loop` |
| `--ref <git-ref>` | Rama o etiqueta para instalación remota desde GitHub (por defecto: `main`, validada con lista blanca) |
| `--dry-run` | Simula las acciones sin modificar archivos |
| `--force` | Permite sobrescribir una carpeta ajena o enlace simbólico existente en la ruta destino |
| `--uninstall` | Desinstala `gauntlet-loop` de forma segura (no borra carpetas sin `SKILL.md`) |

## Cómo se usa

En cualquier chat de Antigravity:

```text
/gauntlet-loop pulir src/pages/Pricing.tsx manteniendo paleta de marca y textos; máximo 4 rondas por pieza
```

1. El agente detecta si es un proyecto desde cero o un pulido sobre MVP, te propone **2 o 3 referentes reales y comprobables** y espera tu elección.
2. Eliges uno (por ejemplo, `"La B"`).
3. Te devuelve un único prompt compacto (140–210 palabras) con la ruta instalada de `blind_pair.py` — o puedes responder `"lánzalo aquí"` para ejecutarlo en la misma sesión.
4. Para ejecuciones largas y continuas en una sesión nueva, puedes combinar el prompt con `/goal` (y añadir `"no cap"` si no quieres tope de rondas).

Tienes cuatro ejemplos completos (incluido pulido de MVP v1 → v2) en [`skills/gauntlet-loop/references/examples.md`](skills/gauntlet-loop/references/examples.md).

## CLI `blind_pair.py`

Utilidad en Python 3.9+ sin dependencias externas que elimina metadatos del **sistema de archivos** (nombres originales, marcas de tiempo y atributos extendidos — los metadatos incrustados como EXIF o PDF no se eliminan) antes de que el crítico vea ninguna versión, guarda los veredictos revelados (protegidos frente a sobrescritura accidental sin `--force`) y genera un informe HTML lado a lado autocontenido leyendo por defecto solo instantáneas dentro de `blind/` (usa `--allow-live-fallback` para permitir archivos origen en vivo):

```bash
# 1a. Preparar un par simple (la salida no revela roles ni modo)
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py stage \
  --bar ref/stripe-pricing.png \
  --candidate out/our-pricing.png \
  --out-dir .blind-staging \
  --label pricing-hero \
  --round 1

# 1b. Preparar un lote multivista (repite --bar y --candidate en el mismo orden)
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py stage \
  --bar ref/desktop.png --bar ref/mobile.png \
  --candidate out/desktop.png --candidate out/mobile.png \
  --out-dir .blind-staging \
  --label pricing-hero \
  --round 1

# 2. Tras el veredicto binario (A o B) del crítico, revelar, guardar la brecha y actualizar report.html en vivo
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py reveal \
  --manifest .blind-staging/sealed/<pair_id>.json \
  --winner B \
  --gap "Contraste del botón principal y espaciado entre tarjetas" \
  --update-report

# 3. Guardia antirregresión (ronda 2+ si gana el referente): ronda N vs mejor acumulado
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py stage \
  --bar out/best-so-far.png \
  --candidate out/round-2.png \
  --mode regression \
  --round 2 \
  --out-dir .blind-staging \
  --label pricing-hero

# 4. Generar informe HTML lado a lado (solo pares revelados; oculta pendientes)
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py report \
  --out-dir .blind-staging

# 5. Limpiar archivos temporales (--keep-report conserva report.html; --force si falta el marcador)
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py clean \
  --out-dir .blind-staging \
  --keep-report
```

## Pruebas automatizadas

```bash
python3 -m unittest discover -s tests -v
python3 evals/gauntlet-loop/checks.py
bash -n install.sh && bash -n tests/test_installer.sh && bash tests/test_installer.sh
```

## Licencia y atribución

Distribuido bajo licencia [Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE).

- **Técnica original:** [Matt Shumer](https://github.com/mshumer) — Gauntlet Loop / [`Claude-of-Duty`](https://github.com/mshumer/Claude-of-Duty).
- **Empaquetado original:** Jay E en [RoboNuggets](https://robonuggets.com) — [`robonuggets/gauntlet-loop`](https://github.com/robonuggets/gauntlet-loop).
- **Cambios en esta edición:** adaptación nativa a Google Antigravity (`invoke_subagent`, `/goal`), modos desde cero y pulido sobre MVP con reglas de marca, arnés de evidencia previo, disciplina de modelos para el crítico, `scripts/blind_pair.py` con soporte simple/multivista, guardia antirregresión ciega (`--mode regression`) e informe HTML post-revelado (`report`), tope de 5 rondas con detección de estancamiento y entrega humana, puerta final de integración, documentación bilingüe, pruebas automatizadas e instalador multiplataforma `install.sh`.
