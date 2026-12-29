// Node 20+, depuis la racine SmartJob. Pas de navigateur ni de réseau.
const fs=require('node:fs'),assert=require('node:assert/strict');
const dir='interface-react/dist/',html=fs.readFileSync(dir+'index.html','utf8');
const bundle=fs.readFileSync(dir+html.match(/src="([^"]+\.js)"/)[1],'utf8');
const code=bundle.slice(bundle.indexOf('const demoMode ='),bundle.lastIndexOf('createRoot(document'));
const cv=new File([fs.readFileSync('tests/fixtures/cv_camille_martin.pdf')],'cv_camille_martin.pdf');
const jsx=(type,props)=>({type,props});
function find(n,pred){
 if(!n || typeof n!=='object')return;
 if(Array.isArray(n)){for(let child of n){let r=find(child,pred);if(r)return r;}return;}
 if(pred(n))return n;
 return find(n.props?.children,pred);
}
(async()=>{
for(const demo of [false,true]){
 let state=[],index=0,requests=[];
 const app={id:1,status:'to_apply',submission:{method:'demo'},job:{source:'demo'},cv_document_id:2,letter_document_id:3};
 const apps=[{...app,submission:undefined},{...app,id:4,submission:{method:'website'},job:{source:'local'}}];
 async function fake(url,opt){requests.push([url,opt.body]);return Response.json(url.startsWith('/api/applications?')?apps:url==='/api/cv/upload'?{upload_path:'/uploads/cv.pdf'}:{status:'succeeded',result:{summary:{application_ids:[1]}}})}
 const ui=Function('location','useState','useEffect','_jsx','_jsxs','_Fragment','fetch',code+';return {Import,Applications,BatchReview,api}')({search:demo?'?mode=demo':''},v=>{let i=index++;if(i>=state.length)state[i]=v;return [state[i],x=>state[i]=x]},f=>f(),jsx,jsx,'fragment',fake);
 state=[cv];await find(ui.Import({contract:'',onPrepared:async()=>{}}),n=>n.type==='form').props.onSubmit({preventDefault(){}});
 assert.deepEqual(JSON.parse(requests[1][1]).criteria,demo?{sources:['demo'],real_only:false}:{real_only:true});
 state=[];index=0;ui.Applications({profiles:[],candidate:7,setSelected:()=>{}});await new Promise(resolve=>setImmediate(resolve));assert.deepEqual(state[0].map(a=>a.id),[demo?1:4]);
 if(demo){
 for(let approved of [false,true]){
 state=[approved,[app]];index=0;
 let button=find(ui.BatchReview({items:[app]}),n=>n.type==='button'&&n.props.children==='Valider et simuler le dépôt');assert.equal(button.props.disabled,!approved);
 }
 await assert.rejects(ui.api('/applications/deliver',{method:'POST',data:{items:[{method:'email'}]}}),/simulation/);
 }
 assert(!requests.some(([u])=>u.includes('deliver')));console.log('OK',demo?'démo':'réel');
}
})()
