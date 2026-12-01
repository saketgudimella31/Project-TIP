import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import { mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { createSVGWindow } from "svgdom";

const require = createRequire(path.join(process.cwd(), "package.json"));
const { JSDOM } = require("jsdom");
const sharp = require("sharp");
const { Resvg } = require("@resvg/resvg-js");

let source = "";

for await (const chunk of process.stdin) {
  source += chunk;
  if (source.length > 50_000) {
    throw new Error("Mermaid source exceeds the size limit");
  }
}

if (!source.trim()) {
  throw new Error("Mermaid source is empty");
}

const dom = new JSDOM("<!doctype html><html><body></body></html>", {
  pretendToBeVisual: true,
});
const { window } = dom;

window.SVGElement.prototype.getBBox = function getBBox() {
  const measurement = createSVGWindow().document.documentElement;
  measurement.innerHTML = this.outerHTML;

  const element = measurement.firstElementChild;
  if (!element || typeof element.getBBox !== "function") {
    throw new Error("Cannot measure Mermaid SVG element");
  }

  const originals = [this, ...this.querySelectorAll("*")];
  const measured = [element, ...element.querySelectorAll("*")];
  for (const [index, measuredElement] of measured.entries()) {
    const fontSize = Number.parseFloat(window.getComputedStyle(originals[index]).fontSize) || 16;
    for (const attribute of ["x", "y", "dx", "dy"]) {
      const value = measuredElement.getAttribute(attribute) || "";
      const match = /^(-?(?:\d+(?:\.\d*)?|\.\d+))em$/.exec(value);
      if (match) {
        measuredElement.setAttribute(attribute, String(Number(match[1]) * fontSize));
      }
    }
  }

  const bounds = element.getBBox();

  return {
    x: bounds.x,
    y: bounds.y,
    width: bounds.width,
    height: bounds.height,
  };
};

window.SVGElement.prototype.getComputedTextLength =
  function getComputedTextLength() {
    return this.getBBox().width;
  };

for (const [name, value] of Object.entries({
  window,
  document: window.document,
  DOMParser: window.DOMParser,
  XMLSerializer: window.XMLSerializer,
  Node: window.Node,
  Element: window.Element,
  HTMLElement: window.HTMLElement,
  SVGElement: window.SVGElement,
  CSSStyleSheet: window.CSSStyleSheet,
  navigator: window.navigator,
  getComputedStyle: window.getComputedStyle.bind(window),
})) {
  Object.defineProperty(globalThis, name, {
    configurable: true,
    value,
    writable: true,
  });
}

try {
  const mermaidUrl = pathToFileURL(require.resolve("mermaid"));
  const { default: mermaid } = await import(mermaidUrl.href);

  mermaid.initialize({
    startOnLoad: false,
    securityLevel: "strict",
    theme: "base",
    look: "classic",
    fontFamily: "Arial, sans-serif",
    themeVariables: {
      background: "#ffffff",
      fontSize: "16px",
      primaryColor: "#eef4f5",
      primaryTextColor: "#162b33",
      primaryBorderColor: "#42616b",
      lineColor: "#42616b",
      secondaryColor: "#f4f5f6",
      tertiaryColor: "#ffffff",
    },
    htmlLabels: false,
    flowchart: {
      htmlLabels: false,
      useMaxWidth: false,
      nodeSpacing: 40,
      rankSpacing: 50,
      padding: 32,
      diagramPadding: 16,
    },
    class: {
      htmlLabels: false,
      useMaxWidth: false,
    },
  });

  const { svg } = await mermaid.render("tip-generated-diagram", source);
  const svgDocument = new window.DOMParser().parseFromString(svg, "image/svg+xml");
  const viewBox = svgDocument.documentElement.getAttribute("viewBox");
  const dimensions = (viewBox || "").trim().split(/[\s,]+/).map(Number);
  const [, , svgWidth, svgHeight] = dimensions;
  if (dimensions.length !== 4 || !dimensions.every(Number.isFinite) || svgWidth <= 0 || svgHeight <= 0) {
    throw new Error("Mermaid returned invalid image dimensions");
  }

  const png = new Resvg(svg, {
    fitTo: { mode: "zoom", value: Math.min(2400 / svgWidth, 6000 / svgHeight) },
    background: "#ffffff",
  }).render().asPng();

  const stats = await sharp(png).stats();
  const isSolidColor = stats.channels.every(
    (channel) => channel.min === channel.max,
  );


  if (isSolidColor) {
    const directory = await mkdtemp(
      path.join(tmpdir(), "tip-diagram-debug-"),
    );

    await writeFile(path.join(directory, "diagram.svg"), svg, "utf8");
    await writeFile(path.join(directory, "diagram.png"), png);

    throw new Error(
      `Rendering produced a single-color PNG. ` +
      `Local diagnostic files saved in: ${directory}`,
    );
  }

  process.stdout.write(png);

} finally {
  window.close();
}