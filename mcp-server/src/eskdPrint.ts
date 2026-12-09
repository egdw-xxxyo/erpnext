/**
 * Tool for checking the «Специфікація ЄСКД» print without opening a PDF.
 *
 * render_eskd_spec_preview returns the sheets as a PNG image block plus the real PDF page count
 * from wkhtmltopdf: when `pdf_pages` is greater than `sheets`, the layout overflows an A4 sheet.
 * Pass `template_html` to try an unsaved layout (System Manager) before saving it into the
 * Print Format «ESKD Specification».
 */

import type { ERPNextClient } from "./index.js";

export const ESKD_PRINT_TOOLS = [
  {
    name: "render_eskd_spec_preview",
    description:
      "Render the ESKD specification print of a BOM and return the sheets as a PNG image so you can look at the layout, plus the PDF page count (pdf_pages > sheets means overflow). Use after editing the Print Format «ESKD Specification»; pass `template_html` to preview an unsaved layout.",
    inputSchema: {
      type: "object",
      properties: {
        bom: { type: "string", description: "BOM name" },
        template_html: {
          type: "string",
          description: "Unsaved Jinja layout to render instead of the Print Format (System Manager only)",
        },
        zoom: { type: "number", description: "Image zoom, default 1.5" },
      },
      required: ["bom"],
    },
  },
];

const NAMES = new Set(ESKD_PRINT_TOOLS.map((t) => t.name));

export function isEskdPrintTool(name: string): boolean {
  return NAMES.has(name);
}

type ToolContent = { type: "text"; text: string } | { type: "image"; data: string; mimeType: string };
type ToolResult = { content: ToolContent[]; isError?: boolean };

const err = (text: string): ToolResult => ({ content: [{ type: "text", text }], isError: true });

export async function handleEskdPrintTool(name: string, args: any, erpnext: ERPNextClient): Promise<ToolResult> {
  if (!erpnext.isAuthenticated()) {
    return err("Not authenticated with ERPNext. Configure ERPNEXT_API_KEY / ERPNEXT_API_SECRET.");
  }
  try {
    if (name !== "render_eskd_spec_preview") return err(`Unknown tool: ${name}`);
    const bom = args?.bom;
    if (!bom) return err("bom is required");
    const callArgs: Record<string, any> = { bom };
    if (args.template_html) callArgs.template_html = args.template_html;
    if (args.zoom) callArgs.zoom = args.zoom;
    const r = await erpnext.callMethod(
      "erpnext.technical_documentation.eskd_spec_print.render_spec_preview",
      callArgs,
    );
    if (!r?.image_base64) return err("Nothing rendered");
    const overflow = r.pdf_pages > r.sheets;
    return {
      content: [
        { type: "image", data: r.image_base64, mimeType: "image/png" },
        {
          type: "text",
          text:
            `${bom}: ${r.sheets} sheet(s) laid out, PDF has ${r.pdf_pages} page(s)` +
            (overflow ? " — OVERFLOW: content spills past an A4 sheet" : " — fits") +
            `. Image zoom ${r.zoom} (794 px = 210 mm at zoom 1).`,
        },
      ],
    };
  } catch (e: any) {
    return err(`Error: ${e?.message ?? e}`);
  }
}
