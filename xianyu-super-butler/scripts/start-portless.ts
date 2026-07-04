const PORTLESS_NAME = "fish";
const PORTLESS_PROXY_PORT = "1355";
const APP_HOST = process.env.API_HOST || "127.0.0.1";
const APP_PORT = process.env.API_PORT || "8080";
const PLAYWRIGHT_BROWSERS_PATH = process.env.PLAYWRIGHT_BROWSERS_PATH || `${process.cwd()}/.playwright-browsers`;

const env = {
  ...process.env,
  API_HOST: APP_HOST,
  API_PORT: APP_PORT,
  PLAYWRIGHT_BROWSERS_PATH,
  PORTLESS_LAN: "1",
  PORTLESS_PORT: PORTLESS_PROXY_PORT,
  PORTLESS_HTTPS: "0",
};

function spawn(cmd: string, args: string[], options: { allowFailure?: boolean } = {}) {
  const child = Bun.spawn([cmd, ...args], {
    env,
    stdout: "inherit",
    stderr: "inherit",
  });

  return child.exited.then((code) => {
    if (code !== 0 && !options.allowFailure) {
      throw new Error(`${cmd} ${args.join(" ")} exited with code ${code}`);
    }
    return code;
  });
}

console.log(`注册 portless: http://${PORTLESS_NAME}.local:${PORTLESS_PROXY_PORT} -> ${APP_HOST}:${APP_PORT}`);
const aliasCode = await spawn("portless", ["alias", PORTLESS_NAME, APP_PORT, "--force"], { allowFailure: true });
if (aliasCode !== 0) {
  console.warn(`portless 路由注册失败（可能已有锁或已存在路由），继续启动应用。请确认 portless list 中存在 ${PORTLESS_NAME}.local:${PORTLESS_PROXY_PORT}。`);
}

console.log(`启动闲鱼超级管家: http://${PORTLESS_NAME}.local:${PORTLESS_PROXY_PORT}`);
const python = Bun.spawn([".venv/bin/python", "Start.py"], {
  env,
  stdout: "inherit",
  stderr: "inherit",
});

const forwardSignal = (signal: NodeJS.Signals) => {
  python.kill(signal);
};

process.on("SIGINT", forwardSignal);
process.on("SIGTERM", forwardSignal);

const code = await python.exited;
process.exit(code ?? 0);
