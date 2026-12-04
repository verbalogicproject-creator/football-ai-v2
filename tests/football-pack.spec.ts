import { test as base, expect } from "@playwright/test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { execFileSync, spawn } from "node:child_process";
import type { ChildProcess } from "node:child_process";
import { once } from "node:events";

const test = base.extend<{
  fixedMatchday: boolean;
  pack: {
    workspace: string;
    url: string;
    start: () => Promise<void>;
    stop: () => Promise<void>;
  };
}>({
  fixedMatchday: [false, { option:true }],
  pack: async ({ request, fixedMatchday }, use, info) => {
    const workspace = mkdtempSync(join(tmpdir(), "football-acceptance-"));
    const cli = process.env.KG_RAG_CLI || "kg-rag";
    const port = String(
      Number(process.env.PACK_TEST_PORT || 18942) + info.parallelIndex,
    );
    const url = "http://127.0.0.1:" + port;
    let server: ChildProcess | undefined;
    async function stop() {
      if (server && server.exitCode === null && !server.signalCode) {
        const exit = once(server, "exit");
        server.kill();
        await exit;
      }
    }
    async function start() {
      const command = fixedMatchday ? (process.env.KG_RAG_CLI ? join(dirname(cli),"python") : "python") : cli;
      const args = fixedMatchday ? ["tests/serve_reference.py",workspace,port] : ["serve","--workspace",workspace,"--port",port];
      server = spawn(command, args, {
        stdio: "inherit",
      });
      await expect
        .poll(
          async () => {
            try {
              return (
                await request.get(url + "/api/projects/default")
              ).status();
            } catch {
              return 0;
            }
          },
          { timeout: 30000 },
        )
        .toBe(200);
    }
    try {
      for (let i = 0; i < 2; i++)
        execFileSync(cli, [
          "pack",
          "install",
          "football",
          "--workspace",
          workspace,
        ]);
      await start();
      await use({ workspace, url, start, stop });
    } finally {
      await stop();
      rmSync(workspace, { recursive: true, force: true });
    }
  },
});
test.setTimeout(120000);
test("offline pack acceptance and project isolation", async ({
  page,
  request,
  pack: { url, start, stop },
}) => {
  async function ask(q: string) {
    await page.getByLabel("Your question").fill(q);
    await page.getByRole("button", { name: "Ask question" }).click();
  }
  async function project(name: string) {
    await page.getByLabel("Workspace project").fill(name);
    await page.getByText("Open project", { exact: true }).click();
  }
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.route("**/*", (route) =>
    route.request().url().startsWith(url) ? route.continue() : route.abort(),
  );
  await page.goto(url + "/pack/");
  await expect(
    page.getByText(
      "This project contains 2 fixtures, 2024-11-10 to 2025-03-16.",
    ),
  ).toBeVisible();
  await ask("What was the Arsenal–Chelsea score across 2024–30?");
  await button("Use stored fixtures").click();
  await expect(
    page.getByRole("heading", {
      name: "Across 2 stored fixtures: Arsenal 2, Chelsea 1.",
      exact: true,
    }),
  ).toBeVisible();
  await button(
    "What was the score when Arsenal hosted Chelsea on March 16, 2025?",
  ).click();
  await expect(
    page.getByRole("heading", { name: "Arsenal 1–0 Chelsea", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: /228920/ }).click();
  await expect(page.getByText("Source · match_history / 228920")).toBeVisible();
  await page.getByLabel("Stream answer").uncheck();
  await ask(
    "Across the two 2024–25 Arsenal and Chelsea fixtures, who scored more goals?",
  );
  await expect(
    page.getByRole("heading", {
      name: "Across 2 stored fixtures: Arsenal 2, Chelsea 1.",
      exact: true,
    }),
  ).toBeVisible();
  for (const ref of ["225652", "228920"]) {
    await page.getByRole("button", { name: new RegExp(ref) }).click();
    await expect(
      page.getByText("Source · match_history / " + ref),
    ).toBeVisible();
  }
  await ask("What was the Arsenal–Chelsea score?");
  await expect(page.getByText("Which fixture do you mean?")).toBeVisible();
  await page.getByRole("button", { name: /228920/ }).click();
  await expect(
    page.getByRole("heading", { name: "Arsenal 1–0 Chelsea", exact: true }),
  ).toBeVisible();
  await ask("Who scored for Arsenal on 2025-03-16?");
  await expect(page.getByText(/Scorer events are missing/)).toBeVisible();
  await button("Explore").click();
  await page.locator(".react-flow__edge").first().click({ force: true });
  await expect(page.locator("dl .marked")).toBeVisible();
  await page.getByLabel("Start from").selectOption("match:228920");
  await page.getByRole("button", { name: "home_team · Arsenal" }).click();
  await page.getByText("Correct this score").click();
  await page.getByLabel("New score").fill("3");
  await page.getByLabel("Reason").fill("Acceptance fixture");
  await page.getByLabel("Supporting evidence").fill("Synthetic worksheet");
  await button("Save and preview").click();
  await expect(
    page.getByText("Arsenal 1–0 Chelsea → Arsenal 3–0 Chelsea"),
  ).toBeVisible();
  await button("Promote").click();
  await expect(button("Reverse")).toBeVisible();
  await stop();
  await start();
  await button("Replay project").click();
  await button("Ask").click();
  await ask("Score for Arsenal on 2025-03-16?");
  await expect(
    page.getByText("Arsenal 3–0 Chelsea", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: /228920/ }).click();
  const scoreAt = (label: string) =>
    page
      .locator("dl div")
      .filter({ has: page.getByText(label, { exact: true }) })
      .locator("dd");
  await expect(scoreAt("Original score")).toHaveText("Arsenal 1–0 Chelsea");
  await expect(scoreAt("Current project score")).toHaveText(
    "Arsenal 3–0 Chelsea",
  );
  await expect(scoreAt("Supporting evidence")).toContainText(
    "Synthetic worksheet",
  );
  await project("second");
  await ask("Score for Arsenal on 2025-03-16?");
  await expect(
    page.getByText("Arsenal 1–0 Chelsea", { exact: true }),
  ).toBeVisible();
  await project("default");
  await button("Corrections").click();
  await button("Reverse").click();
  await button("Ask").click();
  await ask("Score for Arsenal on 2025-03-16?");
  await expect(
    page.getByText("Arsenal 1–0 Chelsea", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: /228920/ }).click();
  await expect(scoreAt("Current project score")).toHaveText(
    "Arsenal 1–0 Chelsea",
  );
  await button("Import").click();
  const header = await (await request.get(url + "/api/template.csv")).text();
  await page.getByLabel("Match CSV").setInputFiles({
    name: "fresh.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      header + "2026-07-01,Northside,City,3,2,Club scorecard\n",
    ),
  });
  await button("Preview import").click();
  await button("Import matches").click();
  await button("Ask").click();
  await expect(
    page.getByText(
      "This project contains 3 fixtures, 2024-11-10 to 2026-07-01.",
    ),
  ).toBeVisible();
  await ask("Who won Northside vs City on 2026-07-01?");
  await expect(
    page.getByText("Northside 3–2 City", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: /csv-/ }).click();
  await expect(page.getByText("Club scorecard", { exact: true })).toBeVisible();
});
test("concurrent competing previews admit one promotion", async ({
  request,
  pack: { url },
}) => {
  const endpoint = url + "/api/projects/stale-preview";
  const question =
    "Across the 2024–25 Arsenal and Chelsea fixtures, who scored more goals?";
  const payload = {
    ref: "228920",
    field: "ft_home",
    value: 3,
    reason: "Test correction",
    evidence: "Test sheet",
    question,
  };
  const first = await (
    await request.post(endpoint + "/drafts", { data: payload })
  ).json();
  const second = await (
    await request.post(endpoint + "/drafts", {
      data: { ...payload, value: 2 },
    })
  ).json();
  const state = await (await request.get(endpoint)).json();
  expect(state.drafts[0].preview).toBe(
    "Across 2 stored fixtures: Arsenal 4, Chelsea 1.",
  );
  const attempts = await Promise.all(
    [first, second].map((id) =>
      request.post(endpoint + "/drafts/" + id + "/promote"),
    ),
  );
  expect(attempts.map((r) => r.status()).sort()).toEqual([200, 409]);
});

test("failed and duplicate CSV commits preserve project coverage", async ({
  request,
  pack: { url },
}) => {
  const endpoint = url + "/api/projects/imports";
  const header = await (await request.get(url + "/api/template.csv")).text();
  const csv = header + "2026-07-01,Northside,City,3,2,Scorecard\n";
  const commit = (csv: string) =>
    request.post(endpoint + "/imports", { data: { csv, commit: true } });
  const coverage = async () =>
    (await (await request.get(endpoint)).json()).coverage;
  const before = await coverage();
  const rejected = await commit(csv + "2026-07-02,A,B,1,invalid,Sheet\n");
  expect(rejected.status()).toBe(400);
  expect((await rejected.json()).detail).toContain("CSV line 3: ft_away");
  expect(await coverage()).toEqual(before);
  expect((await commit(csv)).status()).toBe(200);
  const duplicate = await commit(csv);
  expect(duplicate.status()).toBe(400);
  expect((await duplicate.json()).detail).toMatch(/line 2.*duplicate/);
  expect(await coverage()).toEqual({
    count: 3,
    first: "2024-11-10",
    last: "2026-07-01",
  });
});

test("stream and instant answers agree with their effective source rows", async ({
  request,
  pack: { url },
}) => {
  const endpoint = url + "/api/projects/parity";
  const draft = await (
    await request.post(endpoint + "/drafts", {
      data: {
        ref: "228920",
        field: "ft_home",
        value: 4,
        reason: "Regression check",
        evidence: "Synthetic record",
      },
    })
  ).json();
  expect(
    (await request.post(endpoint + "/drafts/" + draft + "/promote")).status(),
  ).toBe(200);
  for (const [question, refs] of [
    [
      "What was the score when Arsenal hosted Chelsea on March 16, 2025?",
      ["228920"],
    ],
    ["Who won Chelsea vs Arsenal on 10 November 2024?", ["225652"]],
    [
      "Across 2024–25 Arsenal and Chelsea fixtures, who scored more goals?",
      ["225652", "228920"],
    ],
  ] as const) {
    const ask = (stream: boolean) =>
      request.post(endpoint + "/ask", { data: { question, stream } });
    const instant = await (await ask(false)).json();
    const lines = (await (await ask(true)).text()).trim().split("\n");
    expect(JSON.parse(lines[lines.length - 1])).toEqual(instant);
    expect(instant.status).toBe("answered");
    expect([...instant.refs].sort()).toEqual([...refs].sort());
    const totals = new Map<string, number>();
    let expected = "";
    for (const ref of instant.refs) {
      const source = await (
        await request.get(endpoint + "/source/" + ref)
      ).json();
      const { home_team, away_team, ft_home, ft_away } = source.effective;
      expect(source.ref).toBe(ref);
      if (ref === "228920") expect(ft_home).toBe(4);
      expected = home_team + " " + ft_home + "–" + ft_away + " " + away_team;
      totals.set(home_team, (totals.get(home_team) ?? 0) + ft_home);
      totals.set(away_team, (totals.get(away_team) ?? 0) + ft_away);
    }
    if (refs.length > 1)
      expected =
        "Across " +
        refs.length +
        " stored fixtures: " +
        [...totals]
          .sort((a, b) => b[1] - a[1])
          .map(([club, n]) => club + " " + n)
          .join(", ") +
        ".";
    expect(instant.text).toBe(expected);
  }
});

test("mobile briefing keeps fixture context and cited snapshots offline", async ({
  page,
  pack: { workspace, url },
}) => {
  const cli = process.env.KG_RAG_CLI;
  const seed = (rev: string) =>
    execFileSync(cli ? join(dirname(cli), "python") : "python", [
      "tests/seed_briefing.py",
      workspace,
      rev,
    ]);
  seed("1");
  await page.setViewportSize({ width: 360, height: 760 });
  await page.route("**/*", (r) =>
    new URL(r.request().url()).origin === url ? r.continue() : r.abort(),
  );
  await page.goto(url + "/pack/");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const ask = async (q: string) => {
    await page.getByLabel("Your question").fill(q);
    await button("Ask question").click();
  };
  const card = page.locator(".brief-card");
  await ask("Who's next for Arsenal?");
  await expect(card).toContainText("Tottenham v Arsenal");
  await ask("How far apart are they?");
  await expect(card).toContainText("7 places and 11 points");
  await button("Compare standings").click();
  await expect(card).toContainText("7 places and 11 points");
  await ask("What about their last meeting?");
  await expect(card).toContainText("Arsenal 2–1 Tottenham");
  await expect(card).toContainText("7 places and 11 points");
  await button("Last five").click();
  await button("Both").click();
  await expect(card).toContainText("Arsenal form");
  await expect(card).toContainText("Tottenham form");
  // Inspect the same position after the underlying source has a newer version.
  seed("2");
  await card.getByRole("button", { name: "position 1 (30 pts)" }).click();
  await expect(page.locator("article pre")).toContainText('"points": 30');
  await ask("Who’s next for Chelsea?");
  await expect(card).toContainText("Chelsea v Arsenal");
  await expect(card).not.toContainText("Tottenham");
  await button("New conversation").click();
  await ask("How far apart are they?");
  await expect(
    page.getByText("Which Premier League club do you mean?"),
  ).toBeVisible();
  await ask(
    "Who are Arsenal playing next, and how far apart are they in the table?",
  );
  await expect(card).toContainText("7 places and 14 points");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("replay restores a fan reply and its sources in its own project", async ({ page, pack: { url } }) => {
  await page.goto(url + "/pack/");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Fans").click();
  await page.getByRole("combobox", { name: "Club", exact: true }).selectOption("liverpool");
  await page.getByLabel("Ask the fan").fill("Tell me about the Everton derby");
  await button("Ask fan").click();
  const reply = page.locator("article").filter({ hasText: "Tell me about the Everton derby" });
  await expect(reply.getByRole("button", { name: /^derby-/ })).toBeVisible();
  const original = await reply.innerText();
  await page.reload();
  await button("Fans").click();
  await button("Replay last conversation").click();
  await expect(reply.getByRole("button", { name: /^derby-/ })).toBeVisible();
  expect(await reply.innerText()).toBe(original);
  await page.getByRole("combobox", { name: "Club", exact: true }).selectOption("everton");
  await button("Replay last conversation").click();
  await expect(page.getByRole("alert")).toContainText("No saved conversation");
  await page.getByLabel("Workspace project").fill("elsewhere");
  await button("Open project").click();
  await button("Fans").click();
  await button("Replay last conversation").click();
  await expect(page.getByRole("alert")).toContainText("No saved conversation");
});

test.describe("Matchday reference programme",()=>{
  test.use({fixedMatchday:true})
  test("matchday picker, separate drafts, evidence and immutable fan turns", async ({page,pack:{workspace,url}})=>{
  test.setTimeout(180000)
  const {mkdirSync} = await import("node:fs")
  const root = process.env.MATCHDAY_SCREENSHOTS
  const cli = process.env.KG_RAG_CLI
  const errors:string[]=[]
  page.on('pageerror',e=>errors.push(e.message))
  for(const width of [360,390,1280]){
    const project='reference-'+width
    const target=url+'/?project='+project
    const stage=(mode:string)=>execFileSync(cli?join(dirname(cli),'python'):'python',['tests/stage_matchday.py',workspace,project,mode])
    const capture=async(name:string)=>{
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy()
      if(root){mkdirSync(root,{recursive:true});await page.screenshot({path:join(root,width+'-'+name+'.png')})}
    }
    stage('pre')
    await page.setViewportSize({width,height:width===1280?820:780})
    await page.emulateMedia({reducedMotion:'reduce'})
    await page.goto(target)
    const select=(name:string)=>page.getByRole('button',{name,exact:true}).click()
    await expect(page.getByRole('heading',{name:'Pick your side.'})).toBeVisible()
    await page.locator('.ground-hero').evaluate(async hero=>{
      const url=getComputedStyle(hero).backgroundImage.match(/url\("?([^"\)]+)"?\)/)?.[1]
      if(!url)throw Error('Missing stadium photograph')
      const image=new Image();image.src=url
      await Promise.all([image.decode(),document.fonts.ready,...Array.from(document.images,i=>i.decode())])
    })
    await capture('picker')
    await page.getByLabel('Search clubs').fill('Milan')
    await select('AC Milan')
    const draft=page.getByLabel('Message your supporter')
    await expect(draft).toBeInViewport()
    await expect(page.locator('.strip-label')).toContainText('Pre-match')
    await expect(page.locator('.fan-message')).toBeInViewport()
    await capture('pre-match')
    await page.getByLabel('Stream replies').uncheck()
    await draft.fill('Would you take a draw against Inter?')
    await select('Send message')
    await expect(page.getByText('Offline fan',{exact:true})).toBeVisible()
    const original=await page.locator('.fan-message').last().innerText()
    await draft.fill('Milan draft')
    await draft.press('Tab')
    const citation=page.locator('.fan-message').last().getByRole('button').first()
    await citation.focus()
    const scroll=await page.locator('.chat-log').evaluate(el=>el.scrollTop)
    await citation.press('Enter')
    await expect(page.getByRole('dialog')).toContainText('558408')
    await page.keyboard.press('Escape')
    await expect(citation).toBeFocused()
    expect(await page.locator('.chat-log').evaluate(el=>el.scrollTop)).toBe(scroll)
    await expect(draft).toHaveValue('Milan draft')
    await select('Change club')
    await select('FC Internazionale Milano')
    await draft.fill('Would you take a draw against Milan?')
    await page.getByLabel('Stream replies').check()
    await select('Send message')
    await expect(page.getByText('Offline fan',{exact:true})).toBeVisible()
    await draft.fill('Inter draft')
    await page.reload()
    await expect(draft).toHaveValue('Inter draft')
    await expect(page.getByRole('heading',{name:'FC Internazionale Milano'})).toBeVisible()
    await select('Change club')
    stage('ft')
    await select('AC Milan')
    await expect(draft).toHaveValue('Milan draft')
    await expect(page.locator('.strip-label')).toContainText('Full time')
    await expect.poll(()=>page.locator('.fan-message').last().innerText()).toBe(original)
    await citation.click()
    await expect(page.getByRole('dialog')).toContainText('558408')
    await page.keyboard.press('Escape')
    await capture('full-time')
    await draft.fill('Who are our rivals?')
    await select('Send message')
    const edge=page.locator('.fan-message').last().getByRole('button',{name:/rivalry with FC Internazionale Milano/})
    await edge.click()
    await expect(page.getByRole('dialog')).toContainText('long-standing rivalry with Inter')
    await expect(page.getByRole('dialog')).toContainText('1389112488')
    await capture('evidence')
    await page.keyboard.press('Escape')
    await page.goto(url+'/la-liga-chat?project='+project)
    await expect(page.getByRole('heading',{name:'Pick your side.'})).toBeVisible()
  }
  expect(errors).toEqual([])
})

})

test("supporter history stays with the club and opens its exact passage", async ({ page, pack: { url } }) => {
  await page.goto(url + "/?project=pilot-browser");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const sheet = page.getByRole("dialog");
  const ask = async (question: string, detail: string) => {
    await page.getByLabel("Message your supporter").fill(question);
    await button("Send message").click();
    const message = page.locator(".fan-message").last();
    await expect(message).toContainText(detail);
    await expect(message).toContainText("Offline fan");
    return message;
  };

  await button("Premier League").click();
  await button("AFC Bournemouth").click();
  await page.getByLabel("Stream replies").uncheck();
  await ask("Who’s our greatest ever?", "Steve Fletcher");
  await page.getByLabel("Stream replies").check();
  const followup = await ask("What made him special?", "volley");
  await followup.getByRole("button").first().click();
  await expect(sheet).toContainText("Steve Fletcher with a volley");
  await expect(sheet).toContainText("1341463309");
  await page.keyboard.press("Escape");
  await ask("What do we sing?", "Latchem");
  const occasion = await ask("When would I hear it?", "terraces");
  await occasion.getByRole("button").first().click();
  await expect(sheet).toContainText("The Guardian");
  await expect(sheet).toContainText("2015-04-29");
  await expect(sheet.locator("blockquote")).toContainText("sung on the terraces");
  await expect(sheet.getByText("Excerpt fingerprint (SHA-256)")).toBeVisible();
  await page.keyboard.press("Escape");

  for (const [club, detail] of [["Liverpool FC", "complete the Double"], ["Everton FC", "led Liverpool"]]) {
    await button("Change club").click();
    await button("Premier League").click();
    await button(club).click();
    const match = await ask("Tell me about the 1986 Merseyside derby final", detail);
    await expect(match).toContainText("10 May 1986");
    await expect(match).toContainText("3–1");
    await match.getByRole("button", {name: new RegExp(detail)}).click();
    await expect(sheet.locator("blockquote")).toContainText("Liverpool won the match 3–1");
    await page.keyboard.press("Escape");
  }
  await button("Change club").click();
  await button("Premier League").click();
  await button("AFC Bournemouth").click();
  await page.reload();
  await expect(page.locator(".fan-message").last()).toContainText("terraces");
});
