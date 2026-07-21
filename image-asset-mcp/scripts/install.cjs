#!/usr/bin/env node
/**
 * Image Asset RAG MCP Server - Cross-platform installer
 * Supports Linux and Windows, auto-detects Codex and/or OpenCode.
 *
 * Usage:
 *   node scripts/install.cjs
 *   node scripts/install.cjs --api-base http://10.24.116.22:8020
 *   node scripts/install.cjs --no-codex --no-opencode
 */

const fs = require("fs");
const path = require("path");
const { execSync } = require("child_process");
const os = require("os");

const args = process.argv.slice(2);
const DEFAULT_API_BASE_URL = "http://10.24.116.22:8020";
const API_BASE = normalizeBaseUrl(
  getArg("--api-base") || DEFAULT_API_BASE_URL
);
const NO_PROXY = getArg("--no-proxy") || "localhost,127.0.0.1,::1";

const PROJECT_DIR = path.resolve(__dirname, "..");
const SOURCE_FILE = path.join(PROJECT_DIR, "src", "index.ts");
const SKILL_SRC = path.join(
  PROJECT_DIR,
  "skills",
  "image-asset-assistant",
  "SKILL.md"
);
const IS_WIN = os.platform() === "win32";

function getArg(name) {
  const idx = args.indexOf(name);
  if (idx !== -1 && idx < args.length - 1) return args[idx + 1];
  const eq = args.find((a) => a.startsWith(name + "="));
  if (eq) return eq.slice(name.length + 1);
  return null;
}

function hasFlag(name) {
  return args.includes(name);
}

function normalizeBaseUrl(value) {
  return String(value).replace(/\/+$/, "");
}

const SKIP_CODEX = hasFlag("--no-codex");
const SKIP_OPENCODE = hasFlag("--no-opencode");

function run(cmd, opts = {}) {
  console.log(`  $ ${cmd}`);
  try {
    return execSync(cmd, {
      stdio: "pipe",
      encoding: "utf-8",
      ...opts,
    }).trim();
  } catch (e) {
    if (opts.ignoreError) return "";
    throw e;
  }
}

function which(cmd) {
  if (IS_WIN) {
    return run(`where ${cmd}`, { ignoreError: true });
  }
  return run(`which ${cmd}`, { ignoreError: true });
}

function print(label, msg) {
  console.log(`  ${label} ${msg}`);
}

function quotePath(p) {
  return IS_WIN ? `"${p}"` : p;
}

console.log("");
console.log("========================================");
console.log(" Image Asset RAG MCP Server - Installer");
console.log("========================================");
console.log(`  Platform: ${os.platform()} ${os.release()}`);
console.log(`  Project:  ${PROJECT_DIR}`);
console.log(`  API base: ${API_BASE}`);
console.log("");

console.log("[1/4] Checking dependencies...");
if (!fs.existsSync(path.join(PROJECT_DIR, "node_modules"))) {
  console.log("  Installing npm packages...");
  run("npm install", { cwd: PROJECT_DIR });
  print("OK", "npm dependencies installed");
} else {
  print("OK", "npm dependencies already installed");
}

let hasCodex = false;
if (!SKIP_CODEX) {
  const codexBin = which("codex");
  hasCodex = !!codexBin;
  if (hasCodex) {
    console.log("");
    console.log("[2/4] Installing for Codex CLI...");

    run("codex mcp remove image-asset-rag", { ignoreError: true });

    const envFlags = [
      `IMAGE_RAG_API_BASE_URL=${API_BASE}`,
      `no_proxy=${NO_PROXY}`,
    ]
      .map((e) => `--env "${e}"`)
      .join(" ");

    const cmd = `codex mcp add image-asset-rag ${envFlags} -- npx tsx ${quotePath(
      SOURCE_FILE
    )}`;
    run(cmd, { cwd: PROJECT_DIR });
    print("OK", "Codex MCP server registered");

    if (fs.existsSync(SKILL_SRC)) {
      const skillDir = path.join(
        os.homedir(),
        ".codex",
        "skills",
        "image-asset-assistant"
      );
      fs.mkdirSync(skillDir, { recursive: true });
      fs.copyFileSync(SKILL_SRC, path.join(skillDir, "SKILL.md"));
      print("OK", `Skill installed to ${skillDir}`);
    }
  } else {
    print("SKIP", "Codex CLI not found");
  }
} else {
  console.log("");
  console.log("[2/4] Skipping Codex (--no-codex)");
}

let hasOpenCode = false;
if (!SKIP_OPENCODE) {
  const opencodeBin = which("opencode");
  hasOpenCode = !!opencodeBin;
  if (hasOpenCode) {
    console.log("");
    console.log("[3/4] Installing for OpenCode...");

    const configDir = path.join(os.homedir(), ".config", "opencode");
    const configFile = path.join(configDir, "opencode.json");

    let config = { $schema: "https://opencode.ai/config.json", mcp: {} };
    if (fs.existsSync(configFile)) {
      try {
        config = JSON.parse(fs.readFileSync(configFile, "utf-8"));
      } catch {
        console.warn("  Warning: existing config is invalid JSON, overwriting");
      }
    }
    if (!config.mcp) config.mcp = {};

    config.mcp["image-asset-rag"] = {
      type: "local",
      command: ["npx", "tsx", SOURCE_FILE],
      enabled: true,
      environment: {
        IMAGE_RAG_API_BASE_URL: API_BASE,
        no_proxy: NO_PROXY,
      },
    };

    fs.mkdirSync(configDir, { recursive: true });
    fs.writeFileSync(configFile, JSON.stringify(config, null, 2) + "\n");
    print("OK", `OpenCode config updated: ${configFile}`);

    if (fs.existsSync(SKILL_SRC)) {
      const instructionDir = path.join(configDir, "skills");
      fs.mkdirSync(instructionDir, { recursive: true });
      fs.copyFileSync(
        SKILL_SRC,
        path.join(instructionDir, "image-asset-assistant.md")
      );
      print("OK", `Skill installed to ${instructionDir}/image-asset-assistant.md`);

      const instrPath = path.join("skills", "image-asset-assistant.md");
      if (!config.instructions) config.instructions = [];
      if (!config.instructions.includes(instrPath)) {
        config.instructions.push(instrPath);
        fs.writeFileSync(configFile, JSON.stringify(config, null, 2) + "\n");
        print("OK", "Instruction reference added to config");
      }
    }
  } else {
    print("SKIP", "OpenCode not found");
  }
} else {
  console.log("");
  console.log("[3/4] Skipping OpenCode (--no-opencode)");
}

console.log("");
console.log("[4/4] Summary");
console.log("");

if (!hasCodex && !hasOpenCode) {
  console.log("  Neither Codex nor OpenCode was detected.");
  console.log("  Install one of them first, then re-run this script.");
  process.exit(1);
}

console.log("  Installation complete!");
console.log("");
console.log("  Restart your AI assistant to pick up the changes.");
console.log("");

if (hasCodex) {
  console.log("  Codex:  codex mcp list");
}
if (hasOpenCode) {
  console.log("  OpenCode: opencode mcp list");
}
console.log("");
