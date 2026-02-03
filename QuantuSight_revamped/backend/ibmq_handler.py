from qiskit import IBMQ

class IBMQService:
    def __init__(self, api_token: str):
        self.api_token = api_token
        self.provider = None
        self._load_account()

    def _load_account(self):
        try:
            IBMQ.save_account(self.api_token, overwrite=True)
            IBMQ.load_account()
            self.provider = IBMQ.get_provider(hub='ibm-q')
            print("✅ IBM Quantum account loaded successfully")
        except Exception as e:
            print(f"❌ Error loading IBM Quantum account: {e}")

    def get_jobs(self, limit=5):
        if not self.provider:
            return {"error": "Provider not initialized"}
        
        try:
            backend = self.provider.backends(simulator=False)[0]  # pick first real device
            jobs = backend.jobs(limit=limit, status=None)
            
            jobs_list = []
            for job in jobs:
                jobs_list.append({
                    "job_id": job.job_id(),
                    "status": job.status().name,
                    "backend": job.backend().name(),
                    "creation_date": str(job.creation_date())
                })
            return jobs_list
        except Exception as e:
            return {"error": str(e)}
