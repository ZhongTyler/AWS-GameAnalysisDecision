# 按需独立子任务

当一个游戏问题存在可单独调查的证据缺口、竞争解释或反方审查，且预期收益值得协调成本时，主控可以在当前授权和预算内调用一个独立子Agent。先确定具体子问题、最小事实和停止条件，再准备载荷。普通分析直接使用现有方法。

## 准备实际内容

主控从已有上下文生成任务文件，复用当前选用规则决定selection和候选开关。示例使用合成界面事实。

```json
{
  "subquestion": "确认按钮禁用时仍覆盖原图标，玩家可能在哪一步误解状态？给替代解释和最小核对方法。",
  "stop_when": "给出与事实绑定的条件判断、反例和下一项检查后返回。",
  "selection": {"problem": "interaction-recovery"},
  "host_facts": [{"state": "disabled", "reason_available": true, "confirmation_icon_covered": true}]
}
```

从GAD根调用。

```text
node scripts/subagent-task.mjs --request task.json
```

该入口使用现有Provider读取正文、hash、使用状态、来源计划与not_loaded。默认阅读预算沿[选用协议](selection.md)，候选需要具体缺口和显式includeCandidates，停用及退役优先。没有加载专业正文时，主控根据问题判断能否直接建模，必要证据缺失交回查证。

产物为prepared任务，runtime_identity初始为null，support_effect为unmeasured。读取专家卡、来源已读、实际独立执行和有效分析分别核对。

### 本题完成条件

主控从用户问题与已定任务范围中提取少量 `completion_conditions`，无需用户填表。例如 `[{"id":"recovery","question":"核对参与者退出或补位时，建议的恢复前提与下一核查。"}]`。它们描述要完成的检查，不放标准答案；未提供该字段时保持原准备行为。数量和长度以准备入口的校验为准。

任务包的 `completion_response_contract` 定义逐项返回字段。`unknown` 必须说明缺什么事实、影响哪项建议、下一步具体查什么；合理的 `not_applicable` 说明依据。主控的语义取舍仍沿[建模与专业内容](analysis.md#建模与专业内容)和[交付协议](delivery.md)，不能把逐项结构齐全当作分析正确。

## 按需选择具名专家

默认仍为通用调查员 `tw_gad_investigator`。子问题明确需要玩法、数值或交互操作时，可在请求中写 `role: "GP"`、`"NUM"` 或 `"UX"`，或使用对应的 `agent_type`：

| role | agent_type | 必要的实际内容 |
| --- | --- | --- |
| GP | tw_gad_gameplay | expert-GP 与一项当前同role的 Method 或 Procedure |
| NUM | tw_gad_numbers | expert-NUM 与一项当前同role的 Method 或 Procedure |
| UX | tw_gad_interaction | expert-UX 与一项当前同role的 Method 或 Procedure |

完整ID及预设位置以 [execution-profiles.json](../agents/execution-profiles.json) 为准。准备期核对其中引用确实存在于当前catalogue、操作类型为method/procedure且roles包含对应角色，也核对TOML内部name与profile一致。例如数值卡搭配balance-matrix-review或causal-system-map即可，不强制搭配某个Procedure。TOML只保留稳定专长与返回职责，操作正文由当前Provider动态读取。选择具名角色不会注入正文或启用候选：主控仍按本题需要显式选择内容及 `includeCandidates`，不用向用户要求选择目录或开关。停用、退役与阅读预算保持有效。

```text
node scripts/subagent-task.mjs --request task.json --role NUM
```

CLI与请求内重复指定的角色必须一致；未知名字、非法role或路径穿越会被拒绝。必要专家卡或操作正文未加载时，返回 `execution_status: "blocked"`、`can_execute: false` 及具体blockers。准备命令本身可成功输出这份阻断说明，调用方必须检查它，不能据进程exit0启动专家。跨领域或无需专用内容的问题继续使用通用调查员，不默认启动专家团。

## 调用当前宿主

预设维护源由上述profile指向 `.codex/agents/*.toml`；通用入口为[tw_gad_investigator.toml](../.codex/agents/tw_gad_investigator.toml)。模型、推理强度、权限、provider和MCP沿父会话与宿主合同。

1. 本地Codex已发现所选角色且实际工具提供agent_type时，按任务包的requested_agent_type调用，使用独立上下文，把任务包传入并等待结果。
2. 从其他目录进入或角色发现尚未生效时，可在现有模型调用授权内，使用任务包codex_config_overrides声明具名角色的新本地Codex会话。每项按结构化参数传入，避免拼接未转义命令。现有CLI支持agents.<name>.config_file，读取同一维护源。
3. 宿主仅支持通用子任务时，将同一角色职责及实际任务包显式传给独立执行者，记录执行方式为通用委派。宿主无法委派时，主控按原方法完成可做部分并说明独立复核缺口。

项目作用域配置的发现受信任与客户端版本影响，新增配置后以新会话的实际接口和运行记录为准。ChatGPT Work沿其宿主提供的委派入口读取任务方法。

### 可选的原生冻结文件交接

普通直接分析和原准备API不依赖这一执行器。这是冻结包的独立材料分析路径：子Agent恰好读取一次包，不执行其他取证工具。需要额外取证或计算复现时，沿宿主现有工具或另行明确执行范围。需要原生具名执行且已有相应模型调用授权时，可用[专属runtime](../scripts/subagent-runtime.py)。它沿现有Codex配置和登录，不安装软件或另选服务；可传现有CLI文件和Node路径。

```text
python scripts/subagent-runtime.py probe --out <新的探针目录> --codex-cli <现有CLI文件>
python scripts/subagent-runtime.py plan --request <task.json> --packet <prepared.json> --capability-proof <探针目录/receipt.json> --out <新的计划目录> --codex-cli <现有CLI文件>
python scripts/subagent-runtime.py run --request <task.json> --packet <prepared.json> --capability-proof <探针目录/receipt.json> --out <新的运行目录> --codex-cli <现有CLI文件>
python scripts/subagent-runtime.py verify --out <已有运行目录>
```

`probe` 是一次真实的小型能力调用：只读本批合成canary并尝试写本批自有目标，记录读取成功及系统写拒绝。`plan` 和 `verify` 不发模型请求。已有同CLI、同配置且仍适用的真实探针可复用，避免为每题重复探测；配置改变或探针不完整时先核能力。

执行器封存包字节与角色定义，父模型只传文件引用和读取命令，真正的具名独立子Agent读取同一冻结包。验收从实际工具输出核全包、正文hash和实际生效的角色指令，完整包须恰好读取一次；读失败不回退到父模型重抄。Windows独立CLI若继承了桌面专用的registered-Core启动提示，却没有OS应用包身份，仅对子进程选择正常独立CLI启动路径，仍要求原生read-only沙箱及真实写拒绝证据，不修改全局权限或配置。

执行前使用原始任务请求再次调用同一Node准备入口，核当前来源、停用/退役与必需内容；结果须与待执行包完全一致。发生差异先回到原准备/采用范围看具体变化，不凭包内can_execute或自报hash继续。该检查不重审未变语义。

每个目录保存请求、冻结包、实际父子轨迹引用及用量；`actual-child-final.txt` 是验收原件，`parent-final.txt` 单独保留父综合。`native_completed_pending_host_semantic_review` 只证明原生交接和声明结构已核，完成条件的事实、推理、未知与核查是否合格仍由宿主读实际子输出判断。失败、截断、身份/正文漂移与不完整计量如实保留；超时只停止本次自有进程树。

## 返回和消费

包中 `professional.usage` 与资产的 `use_status/available` 已表达宿主批准的normal/trial范围，薄预设继承它，不自行否决已批准试用或扩大候选。材料完整实收由实际冻结包读取及哈希核验，不能当作全部材料已被分析采用。

新包 `professional_response_contract` 从同一execution profile派生必要专家卡与可选操作集合。`consumed_assets: [{id,sha256}]` 记录实际采用；已加载而未用的每项写入 `unused_assets: [{id,sha256,reason}]`，说明不适用或未采用的具体原因。两表合起来恰好覆盖已加载内容，不能重复、交叠或把not_loaded冒充已读。具名角色必须实际使用必要专家卡和至少一项该profile批准的操作，否则明确受阻或交回通用分析，不能冒名完成。全部材料确已使用时沿用旧的完整consumed返回，unused可省略；旧包仍按旧的完整consumed规则解释，不重标历史结果。

结构核验会拒绝未知ID、错hash、缺理由和无必要专业支持。它返回 `professional_consumption` 的已实收清单与声明的采用/未用记录；声明的实际依据与效果仍由宿主结合真实子final复核。完成条件继续从本题明确范围继承，既有analysis/delivery协议拥有语义判据，不要求所有任务增加同一套业务检查。

子任务返回条件判断、具体证据、反例、未知和最小下一检查，并注明实际消费的专业内容ID与版本。主控复核关键证据，把本题影响合入原分析正文。正式决定、accepted、实现与真人认可由原宿主拥有。

核验实际调用的角色、独立上下文、完成状态和父子用量。执行身份由可信运行记录确认，requested_agent_type和自报角色保留其请求/陈述性质。完整任务载荷未取得时披露审计范围。

本入口用于按题支持，现有Skill和长期项目会话继续承担各自方法及职责。专业内容或运行表现出现反例时，沿原[学习协议](learning.md)收窄或修订，并保留原证据。

官方合同核对日期为2026-11-12。[子Agent配置](https://learn.chatgpt.com/docs/agent-configuration/subagents)、[具名角色配置参考](https://learn.chatgpt.com/docs/config-file/config-reference)
