async function fetchJobs() {
    const res = await fetch("http://127.0.0.1:5000/api/jobs");
    const data = await res.json();
  
    const jobsDiv = document.getElementById("jobs");
    jobsDiv.innerHTML = "";
  
    if (data.error) {
      jobsDiv.innerHTML = `<p style="color:red;">Error: ${data.error}</p>`;
      return;
    }
  
    data.forEach(job => {
      const card = document.createElement("div");
      card.className = "job-card";
      card.innerHTML = `
        <h3>Job ID: ${job.job_id}</h3>
        <p><b>Status:</b> ${job.status}</p>
        <p><b>Backend:</b> ${job.backend}</p>
        <p><b>Created:</b> ${job.creation_date}</p>
      `;
      jobsDiv.appendChild(card);
    });
  }
  