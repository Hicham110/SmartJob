const {chromium}=require('playwright'),fs=require('fs'),path=require('path'),assert=require('assert');
(async()=>{
const b=await chromium.launch({executablePath:process.env.CHROME_PATH||chromium.executablePath(),args:['--no-sandbox']});
try{
const p=await b.newPage({viewport:{width:1200,height:940}});p.setDefaultTimeout(3500);
p.on('pageerror',e=>console.error(e.message));
let job=JSON.parse(fs.readFileSync('data/samples/demo_jobs.json')).offers[0];
let app={id:1,job:{...job,source:'demo'},submission:{method:'demo'},status:'to_apply',cv_document_id:2,letter_document_id:3};
let wf={kind:'full',id:'test',status:'running',current_step:'MATCH',steps:[{step:'ANALYZE_CV',status:'completed'},{step:'SEARCH_JOBS',status:'completed'},{step:'MATCH',status:'started'}]};
let input, sent=0;
await p.route('**/*',r=>{
const u=new URL(r.request().url()),x=u.pathname;
if(!x.startsWith('/api/'))return x==='/'||x.startsWith('/assets/')?r.fulfill({path:'interface-react/dist'+(x==='/'?'/index.html':x)}):r.abort();
if(x==='/api/workflows')input=r.request().postDataJSON();
if(x.includes('deliver'))sent++;
return r.fulfill({json:({'/api/candidates':[{id:7,full_name:'Camille Martin'}],'/api/cv/upload':{upload_path:'/uploads/cv.pdf'},'/api/workflows':wf,'/api/workflows/test':{...wf,status:'succeeded',result:{summary:{candidate_id:7,application_ids:[1],offers_found:1}}},'/api/applications':[app,{...app,id:9,job:{title:'Autre poste',source:'local'},submission:{method:'website'}}],'/api/applications/1':app,'/api/documents/2':{id:2},'/api/documents/3':{id:3}})[x]||{}});
});
await p.goto('http://smartjob.test/');
await p.getByText('Essayer avec des offres fictives').click();
await p.setInputFiles('#resume','tests/fixtures/cv_camille_martin.pdf');
const shot=async(s,n)=>{if(process.env.CAPTURES)await p.locator(s).screenshot({path:'../'+n+'.png'})};
await shot('.upload','a');await p.click('.upload button.primary');await p.waitForTimeout(150);
assert.deepEqual(input.criteria.sources,['demo']);await shot('.agent-map-panel','b');
await p.click('.dossier-detail button.primary');await p.waitForSelector('.review .feedback');assert.equal(await p.locator('.dossier').count(),1);await shot('.review','d');
await p.getByText('Passer à la simulation').click();let go=p.getByText('Valider et simuler le dépôt');await go.waitFor();assert(await go.isDisabled());await p.locator('label.check input').last().check();assert(await go.isEnabled());assert.equal(sent,0);
await p.goto('http://smartjob.test/');await p.click('nav button:last-child');await p.waitForSelector('.dossier');assert.equal(await p.locator('.dossier').count(),1);assert((await p.innerText('.dossier')).includes('Autre poste'));
console.log("OK modes, sélection du PDF, filtre, pièces, consentement, aucun dépôt");
}finally{await b.close()}
})()
