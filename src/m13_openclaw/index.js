import { spawn } from "node:child_process";

export default {
  id: "eda-control",
  name: "EDA Control",
  register(api) {
    api.registerCommand({
      name: "eda",
      description: "查状态、截图、触发流水线、暂停",
      acceptsArgs: true,
      requireAuth: true,
      async handler(ctx) {
        const env = process.env;
        if (ctx.channel !== "openclaw-weixin" || !env.EDA_ACCOUNT || !env.EDA_SENDER ||
            ctx.accountId !== env.EDA_ACCOUNT || ctx.senderId !== env.EDA_SENDER ||
            !env.OPENCLAW_GATEWAY_TOKEN || !env.EDA_ROOT || !env.EDA_PYTHON) {
          return { text: "通道身份未通过" };
        }
        const event = {
          channel: ctx.channel, sender: ctx.senderId, account: ctx.accountId,
          text: (ctx.args ?? "").trim(), token: env.OPENCLAW_GATEWAY_TOKEN
        };
        return new Promise((resolve) => {
          const child = spawn(env.EDA_PYTHON, ["-B", "-X", "utf8", "src/m13.py", "channel"], {
            cwd: env.EDA_ROOT, timeout: 15000, stdio: ["pipe", "pipe", "ignore"]
          });
          const failed = () => resolve({ text: "请求未执行，请检查指令、身份和确认有效期" });
          let output = "";
          child.on("error", failed);
          child.stdin.on("error", failed);
          child.stdout.setEncoding("utf8");
          child.stdout.on("data", chunk => { output += chunk; });
          child.on("close", code => code === 0 ? resolve({ text: output.trim() }) : failed());
          child.stdin.end(JSON.stringify(event));
        });
      }
    });
  }
};
