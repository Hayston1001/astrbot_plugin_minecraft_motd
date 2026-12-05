const bridge = window.AstrBotPluginView || window.AstrBotPluginPage;
const form = document.querySelector("#settings");
const enabled = document.querySelector("#enabled");
const editor = document.querySelector("#group-editor");
const list = document.querySelector("#groups");
const empty = document.querySelector("#empty-groups");
const status = document.querySelector("#status");
const save = document.querySelector("#save");
const addGroup = document.querySelector("#add-group");
let choices = [];
let revision = "";
let savedGroups = [];
let nextRule = 0;

function field(root, name) {
  return root.querySelector(`[name="${name}"]`);
}

function clone(name) {
  return document.querySelector(`#${name}-template`).content.firstElementChild.cloneNode(true);
}

function report(text, error = false) {
  status.textContent = text;
  status.dataset.error = String(error);
  if (error) status.focus();
}

function showEditor() {
  editor.hidden = !enabled.checked;
  editor.toggleAttribute("inert", !enabled.checked);
  form.noValidate = !enabled.checked;
}

function updateEmpty() {
  empty.hidden = list.childElementCount > 0;
}

function appendWord(words, add, value = "") {
  const row = clone("word");
  const input = field(row, "keyword");
  input.value = value;
  row.querySelector("[data-remove-word]").onclick = () => {
    if (words.childElementCount === 1) {
      input.value = "";
      input.focus();
    } else {
      row.remove();
      add.focus();
    }
  };
  words.append(row);
  return input;
}

function appendRule(rules, add, data = {}) {
  const rule = clone("rule");
  const words = rule.querySelector("[data-words]");
  const addWord = rule.querySelector("[data-add-word]");
  const edition = field(rule, "edition");
  const custom = field(rule, "use_custom_server");
  const server = field(rule, "server");
  const address = rule.querySelector("[data-address]");
  address.id = `route-address-${++nextRule}`;
  custom.setAttribute("aria-controls", address.id);
  edition.value = data.edition || "java";
  server.value = data.server || "";
  custom.checked = data.use_custom_server === true;
  const showAddress = () => {
    address.hidden = !custom.checked;
    server.disabled = !custom.checked;
    server.required = custom.checked;
    server.placeholder = edition.value === "java" ? "域名或 IP:25565" : "域名或 IP:19132";
  };
  edition.addEventListener("change", showAddress);
  custom.addEventListener("change", showAddress);
  showAddress();
  const initialWords = Array.isArray(data.keywords) && data.keywords.length ? data.keywords : [""];
  for (const word of initialWords) appendWord(words, addWord, word);
  addWord.onclick = () => appendWord(words, addWord).focus();
  rule.querySelector("[data-remove-rule]").onclick = () => {
    rule.remove();
    add.focus();
  };
  rules.append(rule);
  return field(rule, "keyword");
}

function appendGroup(data = {}) {
  const group = clone("group");
  const picker = field(group, "group");
  picker.add(new Option(choices.length ? "请选择群聊" : "暂无已识别的群聊", ""));
  picker.options[0].disabled = true;
  for (const item of choices) picker.add(new Option(item.label, item.value));
  picker.value = data.group || "";
  const setTitle = () => {
    group.querySelector("summary").textContent = picker.value ? picker.selectedOptions[0].text : "新群配置";
  };
  picker.addEventListener("change", setTitle);
  setTitle();
  for (const name of ["java_server", "bedrock_server"]) field(group, name).value = data[name] || "";
  const rules = group.querySelector("[data-rules]");
  const add = group.querySelector("[data-add-rule]");
  for (const rule of data.keyword_routes || []) appendRule(rules, add, rule);
  add.onclick = () => appendRule(rules, add).focus();
  group.querySelector("[data-remove-group]").onclick = () => {
    group.remove();
    updateEmpty();
    addGroup.focus();
  };
  list.append(group);
  updateEmpty();
  return picker;
}

function readGroups() {
  return [...list.children].map(group => ({
    group: field(group, "group").value,
    java_server: field(group, "java_server").value,
    bedrock_server: field(group, "bedrock_server").value,
    keyword_routes: [...group.querySelector("[data-rules]").children].map(rule => ({
      keywords: [...rule.querySelectorAll('[name="keyword"]')].map(input => input.value),
      edition: field(rule, "edition").value,
      use_custom_server: field(rule, "use_custom_server").checked,
      server: field(rule, "server").value,
    })),
  }));
}

function applyData(data) {
  if (!Array.isArray(data?.groups)) {
    throw new Error(data?.message || "未能读取群配置.");
  }
  revision = data.revision;
  choices = data.choices;
  savedGroups = data.groups;
  enabled.checked = data.enabled;
  list.replaceChildren();
  for (const group of savedGroups) appendGroup(group);
  showEditor();
  updateEmpty();
}

enabled.addEventListener("change", showEditor);
addGroup.onclick = () => appendGroup().focus();
form.addEventListener("invalid", event => {
  const group = event.target.closest("details");
  if (group) group.open = true;
}, true);
form.addEventListener("submit", async event => {
  event.preventDefault();
  const payload = { enabled: enabled.checked, groups: enabled.checked ? readGroups() : savedGroups, revision };
  document.querySelector("#controls").disabled = true;
  report("正在保存群配置...");
  try {
    applyData(await bridge.apiPost("group-settings", payload));
    report("群配置已保存.");
  } catch (error) {
    report(error.message || "群配置保存失败.", true);
  } finally {
    document.querySelector("#controls").disabled = false;
    if (status.dataset.error !== "true") save.focus();
  }
});

try {
  await bridge.ready();
  applyData(await bridge.apiGet("group-settings"));
  document.querySelector("#controls").disabled = false;
  report("");
} catch (error) {
  report(error.message || "群配置读取失败.", true);
}
