import {defineConfig} from '@playwright/test';
export default defineConfig({
 testDir:'./tests', workers:1, use:{baseURL:'http://127.0.0.1:8000',browserName:'chromium'},
 webServer:{command:'python -m uvicorn api:app --app-dir .. --host 127.0.0.1 --port 8000',url:'http://127.0.0.1:8000/health',reuseExistingServer:false,env:{SEARCH_DB:'../.ui-test.db',SEARCH_LLM_ENDPOINT:'',SEARCH_LLM_MODEL:'',SEARCH_POSTGRES_DSN:''}},
});
