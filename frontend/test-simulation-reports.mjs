import {createServer} from 'vite'
import assert from 'node:assert/strict'
import {createElement as h} from 'react'
import {renderToStaticMarkup as render} from 'react-dom/server'
const server=await createServer({configFile:false,server:{middlewareMode:true,hmr:false,watch:null},appType:'custom',optimizeDeps:{noDiscovery:true}})
try{
 const {SimulationView}=await server.ssrLoadModule('/src/Simulation.jsx')
 const room={room:'Sim A',health:'Complete',summary:{period:'P1',teacher:'Fixture',status:'Late start',end_assessment:{status:'Ended early'},presence_summary:{coverage_percent:85,missing_minutes:3,detected_minutes:12,meets_75:null},events:[{report:'Early End Report',status:'Ended early',return_time:'2026-01-01T09:10:00Z',evidence:[]}]}}
 const view=(rooms,running=false)=>render(h(SimulationView,{data:{rooms,running},reportsOnly:true}))
 assert.equal(view([]),'')
 const html=view([room,{...room,room:'Sim B',health:'Reconnecting'}],true)
 for(const item of ['Sim A','Late start','No data','Returned','Synthetic data','Simulation running'])assert.ok(html.includes(item),item)
 assert.doesNotMatch(html,/Sim B|Start simulation|Stop and clear|<progress/)
 assert.match(view([room,{...room,room:'Sim B'}]),/Sim B/)
 console.log('PASS simulation reports')
}finally{await server.close()}
