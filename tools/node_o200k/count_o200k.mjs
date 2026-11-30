// Reads a JSON object {label: text} on stdin and prints {label: o200k_base token count}.
import { Tiktoken } from "js-tiktoken/lite";
import o200k_base from "js-tiktoken/ranks/o200k_base";

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const texts = JSON.parse(Buffer.concat(chunks).toString("utf8"));
const enc = new Tiktoken(o200k_base);
const counts = {};
for (const [label, text] of Object.entries(texts)) counts[label] = enc.encode(text).length;
process.stdout.write(JSON.stringify(counts));
