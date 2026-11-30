import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {execFileSync,spawnSync} from 'node:child_process';
import {prepareSubagentTask,subagentType} from '../scripts/subagent-task.mjs';
const root=path.resolve(import.meta.dirname,'..');
const profiles=JSON.parse(fs.readFileSync(path.join(root,'agents/execution-profiles.json'),'utf8')).profiles;
const base={subquestion:'Synthetic bounded professional question',stop_when:'Return one grounded finding, alternative and next check.',host_facts:[]};
let checks=0;
const generic=prepareSubagentTask(base);assert.equal(subagentType,'tw_gad_investigator');assert.equal(generic.schema,'gad-subagent-task/v1');assert.equal(generic.execution_status,'prepared');assert.deepEqual(generic.professional.assets,[]);checks++;
for(const operation of ['PRO-LVL-002-knowledge-dependency-review','PRO-XD-002-whole-experience-review']){
 const scoped=prepareSubagentTask({...base,role:'GP',selection:{ids:['expert-GP',operation],includeCandidates:true}});
 assert.equal(scoped.can_execute,true);assert.ok(scoped.professional.assets.find(a=>a.id===operation).roles.includes('GP'));checks++;
}
const wrongDomain=prepareSubagentTask({...base,role:'GP',selection:{ids:['expert-GP','PRO-NUM-001-anchor-distribution-calibration'],includeCandidates:true}});
assert.equal(wrongDomain.can_execute,false);assert.ok(wrongDomain.blockers.some(b=>b.code==='required_operation_not_loaded'));checks++;
for(const [role,operation] of [['GP','causal-system-map'],['NUM','balance-matrix-review'],['NUM','causal-system-map'],['UX','experience-hypothesis-chain'],['GP','PRO-XD-001-experience-symptom-diagnosis'],['UX','PRO-XD-001-experience-symptom-diagnosis']]){
 const prepared=prepareSubagentTask({...base,role,selection:{ids:['expert-'+role,operation],includeCandidates:true}});
 assert.equal(prepared.can_execute,true);assert.deepEqual(prepared.professional.assets.map(a=>a.id),['expert-'+role,operation]);checks++;
}
const operationOnly=prepareSubagentTask({...base,role:'NUM',selection:{ids:['balance-matrix-review','causal-system-map'],includeCandidates:true}});
assert.equal(operationOnly.can_execute,false);assert.ok(operationOnly.blockers.some(b=>b.id==='expert-NUM'));checks++;
const fullyTruncated=prepareSubagentTask({...base,role:'NUM',selection:{ids:['expert-NUM','balance-matrix-review'],includeCandidates:true},reading_budget:{maxAssets:3,maxCharacters:100}});
assert.equal(fullyTruncated.can_execute,false);assert.deepEqual(fullyTruncated.professional.assets,[]);assert.equal(fullyTruncated.professional.not_loaded.length,2);checks++;
for(const profile of profiles){
 const text=fs.readFileSync(path.join(root,profile.config_file),'utf8');
 assert.match(text,new RegExp('^name = "'+profile.agent_type+'"','m'));
 assert.doesNotMatch(text,/^(?:model|model_provider|model_reasoning_effort|sandbox_mode|approval_policy|tools|mcp_servers)\s*=/m);checks++;
 if(!profile.role)continue;
 const request={...base,agent_type:profile.agent_type,selection:{ids:[...profile.required_assets,profile.required_any_of[0]],includeCandidates:true}};
 const prepared=prepareSubagentTask(request);assert.equal(prepared.execution_status,'prepared');assert.equal(prepared.can_execute,true);assert.equal(prepared.requested_role,profile.role);assert.equal(prepared.runtime_identity,null);assert.equal(prepared.professional.sources_read,false);assert.equal(prepared.support_effect,'unmeasured');checks++;
 assert.equal(prepareSubagentTask({...request,agent_type:undefined,role:profile.role}).requested_agent_type,profile.agent_type);checks++;
 const absent=prepareSubagentTask({...base,agent_type:profile.agent_type});assert.equal(absent.execution_status,'blocked');assert.equal(absent.can_execute,false);assert.ok(absent.blockers.length);checks++;
 const optInMissing=prepareSubagentTask({...request,selection:{...request.selection,includeCandidates:false}});assert.equal(optInMissing.execution_status,'blocked');assert.ok(!optInMissing.professional.assets.some(a=>a.id===profile.required_assets[0]));checks++;
 const short=prepareSubagentTask({...request,reading_budget:{maxAssets:1,maxCharacters:100000}});assert.equal(short.execution_status,'blocked');assert.ok(short.professional.not_loaded.length);checks++;
 const cardOnly=prepareSubagentTask({...request,selection:{ids:profile.required_assets,includeCandidates:true}});assert.equal(cardOnly.execution_status,'blocked');assert.ok(cardOnly.blockers.some(b=>b.code==='required_operation_not_loaded'));checks++;
}
for(const agent_type of ['../tw_gad_gameplay','tw_gad_gameplay/../../x','unknown','GP']){assert.throws(()=>prepareSubagentTask({...base,agent_type}),/agent_type/);checks++;}
for(const agent_type of [null,17,['tw_gad_numbers'],{toString:()=> 'tw_gad_numbers'}]){assert.throws(()=>prepareSubagentTask({...base,agent_type}),/agent_type must be a string/);checks++;}
assert.throws(()=>prepareSubagentTask({...base,role:'COM'}),/role/);checks++;
assert.throws(()=>prepareSubagentTask({...base,role:'GP',agent_type:'tw_gad_numbers'}),/mismatch/);checks++;
assert.throws(()=>prepareSubagentTask({...base,role:'GP',agent_type:subagentType}),/mismatch/);checks++;
const temporary=fs.mkdtempSync(path.join(os.tmpdir(),'gad-expert-profiles-'));
try{
 const catalogue=JSON.parse(fs.readFileSync(path.join(root,'agents/catalogue.json'),'utf8'));
 const files=['agents/catalogue.json','agents/problem-routes.json','agents/execution-profiles.json','learning/state.json',...profiles.map(p=>p.config_file),...catalogue.assets.map(a=>a.path)];
 for(const file of files){const dest=path.join(temporary,file);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.copyFileSync(path.join(root,file),dest);}
 const stateFile=path.join(temporary,'learning/state.json'),originalState=fs.readFileSync(stateFile,'utf8'),state=JSON.parse(originalState);
 state.assets['expert-GP']={...(state.assets['expert-GP']??{}),eligibility:'disabled'};fs.writeFileSync(stateFile,JSON.stringify(state));
 const request={...base,role:'GP',selection:{ids:['expert-GP','PRO-GP-001-mechanic-cross-context-greybox'],includeCandidates:true}};
 const blocked=prepareSubagentTask(request,temporary);assert.equal(blocked.execution_status,'blocked');assert.ok(blocked.professional.usage.some(a=>a.id==='expert-GP'&&a.status==='disabled'));checks++;
 const methodRequest={...base,role:'NUM',selection:{ids:['expert-NUM','balance-matrix-review'],includeCandidates:true}};
 const methodState=JSON.parse(originalState);methodState.assets['balance-matrix-review']={...(methodState.assets['balance-matrix-review']??{}),eligibility:'disabled'};fs.writeFileSync(stateFile,JSON.stringify(methodState));
 const disabledMethod=prepareSubagentTask(methodRequest,temporary);assert.equal(disabledMethod.can_execute,false);assert.ok(disabledMethod.blockers.some(b=>b.code==='required_operation_not_loaded'));assert.ok(disabledMethod.professional.usage.some(a=>a.id==='balance-matrix-review'&&a.status==='disabled'));checks++;
 fs.writeFileSync(stateFile,originalState);
 const roleFile=path.join(temporary,'.codex/agents/tw_gad_numbers.toml'),originalRole=fs.readFileSync(roleFile,'utf8');
 fs.writeFileSync(roleFile,originalRole.replace('name = "tw_gad_numbers"','name = "tw_gad_gameplay"'));assert.throws(()=>prepareSubagentTask(methodRequest,temporary),/TOML name/);checks++;
 fs.writeFileSync(roleFile,originalRole+'\nname = "tw_gad_numbers"\n');assert.throws(()=>prepareSubagentTask(methodRequest,temporary),/TOML name/);checks++;
 fs.writeFileSync(roleFile,originalRole);
 const profilePath=path.join(temporary,'agents/execution-profiles.json'),originalProfiles=fs.readFileSync(profilePath,'utf8');
 for(const invalid of ['missing-operation','expert-NUM','PRO-UX-001-state-input-feedback-recovery-audit']){
  const mutant=JSON.parse(originalProfiles);mutant.profiles.find(p=>p.role==='NUM').required_any_of=[invalid];fs.writeFileSync(profilePath,JSON.stringify(mutant));assert.throws(()=>prepareSubagentTask(methodRequest,temporary),/Invalid expert content requirements/);checks++;
 }
 fs.writeFileSync(profilePath,originalProfiles);
 const configFile=path.join(temporary,'agents/execution-profiles.json'),config=JSON.parse(fs.readFileSync(configFile,'utf8'));config.profiles.find(p=>p.role==='GP').config_file='../outside.toml';fs.writeFileSync(configFile,JSON.stringify(config));assert.throws(()=>prepareSubagentTask(request,temporary),/identity\/path/);checks++;
 const input=path.join(temporary,'request.json');fs.writeFileSync(input,JSON.stringify(base));
 const cli=JSON.parse(execFileSync(process.execPath,[path.join(root,'scripts/subagent-task.mjs'),'--request',input,'--role','NUM'],{encoding:'utf8'}));assert.equal(cli.requested_agent_type,'tw_gad_numbers');assert.equal(cli.execution_status,'blocked');checks++;
 fs.writeFileSync(input,JSON.stringify({...base,agent_type:'tw_gad_gameplay'}));const conflict=spawnSync(process.execPath,[path.join(root,'scripts/subagent-task.mjs'),'--request',input,'--agent-type','tw_gad_numbers'],{encoding:'utf8'});assert.notEqual(conflict.status,0);assert.match(conflict.stderr,/Conflicting/);checks++;
 const duplicate=spawnSync(process.execPath,[path.join(root,'scripts/subagent-task.mjs'),'--request',input,'--role','GP','--role','GP'],{encoding:'utf8'});assert.notEqual(duplicate.status,0);assert.match(duplicate.stderr,/Usage/);checks++;
}finally{
 const resolved=fs.realpathSync(temporary);assert.equal(path.dirname(resolved),fs.realpathSync(os.tmpdir()));assert.ok(path.basename(resolved).startsWith('gad-expert-profiles-'));fs.rmSync(resolved,{recursive:true,force:true});
}
console.log(`PASS: ${checks} expert-profile preparation/eligibility/CLI checks; no model runtime executed.`);
