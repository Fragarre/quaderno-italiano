import "dotenv/config";
import express from "express";
import OpenAI from "openai";
import path from "node:path";
import { fileURLToPath } from "node:url";

const app = express();
const root = path.dirname(fileURLToPath(import.meta.url));
const port = Number(process.env.PORT || 3000);
const model = process.env.OPENAI_MODEL || "gpt-4.1-mini";

app.use(express.json({ limit: "10kb" }));
app.use(express.static(root));

const schema = {
  type: "object",
  additionalProperties: false,
  required: ["infinitive", "translation", "conjugations"],
  properties: {
    infinitive: { type: "string" },
    translation: { type: "string" },
    conjugations: {
      type: "array",
      minItems: 6,
      maxItems: 6,
      items: {
        type: "object",
        additionalProperties: false,
        required: ["person", "presente", "passatoProssimo", "imperfetto", "futuro", "condizionale"],
        properties: {
          person: { type: "string", enum: ["io", "tu", "lui/lei", "noi", "voi", "loro"] },
          presente: { type: "string" },
          passatoProssimo: { type: "string" },
          imperfetto: { type: "string" },
          futuro: { type: "string" },
          condizionale: { type: "string" }
        }
      }
    }
  }
};

app.post("/api/conjugate", async (req, res) => {
  const verb = String(req.body?.verb || "").trim();
  const suppliedTranslation = String(req.body?.translation || "").trim();
  if (!verb || verb.length > 80) {
    return res.status(400).json({ error: "Indica un verbo italiano válido en infinitivo." });
  }
  if (!process.env.OPENAI_API_KEY) {
    return res.status(500).json({ error: "Falta OPENAI_API_KEY en el archivo .env." });
  }

  try {
    const client = new OpenAI({ apiKey: process.env.OPENAI_API_KEY, timeout: 45000, maxRetries: 0 });
    const response = await client.responses.create({
      model,
      instructions: "Eres un profesor riguroso de italiano para hispanohablantes. Devuelve exclusivamente datos correctos y completos. Conjuga el verbo italiano para las seis personas exactamente en este orden: io, tu, lui/lei, noi, voi, loro. Cada objeto de conjugations representa una persona, no un tiempo. Rellena presente, passatoProssimo, imperfetto, futuro y condizionale. Para el passato prossimo incluye auxiliar y participio. Conserva las variantes de género con /a cuando correspondan.",
      input: `Verbo solicitado: ${verb}\nTraducción al castellano aportada por la persona usuaria: ${suppliedTranslation || "no indicada; propón una traducción precisa"}`,
      text: {
        format: {
          type: "json_schema",
          name: "italian_verb_conjugation",
          strict: true,
          schema
        }
      }
    });
    const result = JSON.parse(response.output_text);
    const people = ["io", "tu", "lui/lei", "noi", "voi", "loro"];
    if (!Array.isArray(result.conjugations) || result.conjugations.length !== 6 || result.conjugations.some((row, index) => row.person !== people[index])) {
      throw new Error("La respuesta de conjugación no tiene el formato esperado.");
    }
    result.rows = [["Persona", "Presente", "Passato prossimo", "Imperfetto", "Futuro", "Condizionale"], ...result.conjugations.map(row => [row.person, row.presente, row.passatoProssimo, row.imperfetto, row.futuro, row.condizionale])];
    delete result.conjugations;
    res.json(result);
  } catch (error) {
    const status = Number(error?.status) || 502;
    const detail = String(error?.error?.message || error?.message || "Error desconocido").replace(/sk-[A-Za-z0-9_-]+/g, "[clave oculta]");
    console.error("Error al generar una conjugación:", { status, detail });
    res.status(status >= 400 && status < 600 ? status : 502).json({ error: `OpenAI no pudo generar la conjugación: ${detail}` });
  }
});

app.listen(port, () => {
  console.log(`Quaderno d’italiano: http://localhost:${port}`);
});
