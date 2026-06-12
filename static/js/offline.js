class OfflineDB {
  constructor() {
    this.dbName = 'ccmis_offline';
    this.dbVersion = 1;
    this.db = null;
  }

  init() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(this.dbName, this.dbVersion);

      request.onerror = (e) => reject('Database error: ' + e.target.error);

      request.onsuccess = (e) => {
        this.db = e.target.result;
        resolve();
      };

      request.onupgradeneeded = (e) => {
        this.db = e.target.result;
        if (!this.db.objectStoreNames.contains('projects')) {
          this.db.createObjectStore('projects', { keyPath: 'id' });
        }
        if (!this.db.objectStoreNames.contains('pending_updates')) {
          this.db.createObjectStore('pending_updates', { keyPath: 'client_id' });
        }
      };
    });
  }

  cacheProjects(projects) {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction('projects', 'readwrite');
      const store = tx.objectStore('projects');
      store.clear();
      projects.forEach(p => store.add(p));
      tx.oncomplete = () => resolve();
      tx.onerror = (e) => reject(e.target.error);
    });
  }

  getProjects() {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction('projects', 'readonly');
      const store = tx.objectStore('projects');
      const req = store.getAll();
      req.onsuccess = () => resolve(req.result);
      req.onerror = (e) => reject(e.target.error);
    });
  }

  addPendingUpdate(update) {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction('pending_updates', 'readwrite');
      const store = tx.objectStore('pending_updates');
      store.put(update);
      tx.oncomplete = () => resolve();
      tx.onerror = (e) => reject(e.target.error);
    });
  }

  getPendingUpdates() {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction('pending_updates', 'readonly');
      const store = tx.objectStore('pending_updates');
      const req = store.getAll();
      req.onsuccess = () => resolve(req.result);
      req.onerror = (e) => reject(e.target.error);
    });
  }

  removePendingUpdate(clientId) {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction('pending_updates', 'readwrite');
      const store = tx.objectStore('pending_updates');
      store.delete(clientId);
      tx.oncomplete = () => resolve();
      tx.onerror = (e) => reject(e.target.error);
    });
  }

  getPendingCount() {
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction('pending_updates', 'readonly');
      const store = tx.objectStore('pending_updates');
      const req = store.count();
      req.onsuccess = () => resolve(req.result);
      req.onerror = (e) => reject(e.target.error);
    });
  }
}

class SyncManager {
  constructor(db) {
    this.db = db;
  }

  getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
      const cookies = document.cookie.split(';');
      for (let i = 0; i < cookies.length; i++) {
        const cookie = cookies[i].trim();
        if (cookie.substring(0, name.length + 1) === (name + '=')) {
          cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
          break;
        }
      }
    }
    return cookieValue;
  }

  async fetchAndCacheProjects() {
    if (!navigator.onLine) return;
    try {
      const response = await fetch('/api/my-projects/', {
        headers: {
          'X-CSRFToken': this.getCookie('csrftoken'),
          'Accept': 'application/json'
        }
      });
      if (!response.ok) throw new Error('Failed to fetch projects');
      const projects = await response.json();
      await this.db.cacheProjects(projects);
      return projects;
    } catch (e) {
      console.error(e);
      return null;
    }
  }

  async syncPendingUpdates() {
    if (!navigator.onLine) {
      this.showToast('You are offline. Cannot sync.', 'warning');
      return false;
    }

    const updates = await this.db.getPendingUpdates();
    if (updates.length === 0) {
      this.showToast('Nothing to sync.', 'info');
      return true;
    }

    try {
      const response = await fetch('/api/sync/updates/', {
        method: 'POST',
        headers: {
          'X-CSRFToken': this.getCookie('csrftoken'),
          'Content-Type': 'application/json',
          'Accept': 'application/json'
        },
        body: JSON.stringify(updates)
      });
      
      if (!response.ok) throw new Error('Sync request failed');
      const result = await response.json();
      
      let syncedCount = 0;
      for (let item of result.synced) {
        await this.db.removePendingUpdate(item.client_id);
        syncedCount++;
      }
      
      if (syncedCount > 0) {
        this.showToast(`Successfully synced ${syncedCount} updates.`, 'success');
        // Refresh project list after sync
        await this.fetchAndCacheProjects();
        return true;
      }
      
      if (result.errors && result.errors.length > 0) {
        this.showToast(`Failed to sync ${result.errors.length} updates.`, 'danger');
        return false;
      }
      
      return true;
    } catch (e) {
      console.error(e);
      this.showToast('Sync failed. Will try again later.', 'danger');
      return false;
    }
  }

  showToast(message, type) {
    const toastHtml = `
      <div class="toast align-items-center text-bg-${type} border-0 show" role="alert" aria-live="assertive" aria-atomic="true" style="position: fixed; top: 20px; right: 20px; z-index: 9999;">
        <div class="d-flex">
          <div class="toast-body">
            ${message}
          </div>
          <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close" onclick="this.parentElement.parentElement.remove()"></button>
        </div>
      </div>
    `;
    document.body.insertAdjacentHTML('beforeend', toastHtml);
    setTimeout(() => {
      const toasts = document.querySelectorAll('.toast');
      toasts.forEach(t => t.remove());
    }, 4000);
  }
}

class FieldTracker {
  constructor() {
    this.db = new OfflineDB();
    this.syncMgr = new SyncManager(this.db);
    this.currentProjectId = null;
  }

  async init() {
    await this.db.init();
    this.setupEventListeners();
    this.updateConnectionStatus();
    await this.refreshUI();
    
    if (navigator.onLine) {
      await this.syncMgr.fetchAndCacheProjects();
      await this.refreshUI();
    }
  }

  setupEventListeners() {
    window.addEventListener('online', () => this.updateConnectionStatus());
    window.addEventListener('offline', () => this.updateConnectionStatus());

    const syncBtn = document.getElementById('syncBtn');
    if (syncBtn) {
      syncBtn.addEventListener('click', async () => {
        syncBtn.disabled = true;
        const originalText = syncBtn.innerHTML;
        syncBtn.innerHTML = '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> Syncing...';
        await this.syncMgr.syncPendingUpdates();
        await this.refreshUI();
        syncBtn.innerHTML = originalText;
        syncBtn.disabled = false;
      });
    }

    const updateForm = document.getElementById('offlineUpdateForm');
    if (updateForm) {
      updateForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        await this.submitUpdate();
      });
      
      // Update progress value display
      const progressInput = document.getElementById('progressPercent');
      const progressValue = document.getElementById('progressValue');
      if (progressInput && progressValue) {
        progressInput.addEventListener('input', (e) => {
          progressValue.textContent = e.target.value + '%';
        });
      }
    }
  }

  updateConnectionStatus() {
    const isOnline = navigator.onLine;
    const statusDot = document.getElementById('statusDot');
    const statusText = document.getElementById('statusText');
    
    if (statusDot && statusText) {
      if (isOnline) {
        statusDot.className = 'status-dot online';
        statusText.textContent = 'Online';
      } else {
        statusDot.className = 'status-dot offline pulse';
        statusText.textContent = 'Offline';
      }
    }
  }

  async refreshUI() {
    await this.renderProjects();
    await this.renderPendingUpdates();
    await this.updateSyncBadge();
  }

  async updateSyncBadge() {
    const count = await this.db.getPendingCount();
    const badges = document.querySelectorAll('.offline-sync-badge');
    badges.forEach(b => {
      if (count > 0) {
        b.textContent = count;
        b.style.display = 'inline-block';
      } else {
        b.style.display = 'none';
      }
    });
    
    const syncBadge = document.getElementById('syncBadge');
    if (syncBadge) {
      if (count > 0) {
        syncBadge.textContent = count;
        syncBadge.style.display = 'inline-block';
      } else {
        syncBadge.style.display = 'none';
      }
    }
  }

  getStatusColor(status) {
    switch(status) {
      case 'PLANNED': return '#6366f1';
      case 'ACTIVE': return '#22c55e';
      case 'ON_HOLD': return '#f59e0b';
      case 'COMPLETED': return '#64748b';
      default: return '#64748b';
    }
  }

  async renderProjects() {
    const container = document.getElementById('projectsGrid');
    if (!container) return;

    const projects = await this.db.getProjects();
    container.innerHTML = '';

    if (projects.length === 0) {
      container.innerHTML = '<div class="col-12 text-center py-5 text-muted">No projects found. Please connect to the internet to load your projects.</div>';
      return;
    }

    projects.forEach(p => {
      const card = document.createElement('div');
      card.className = 'col-12 col-md-6 mb-3';
      const progress = p.current_progress || 0;
      const lastUpdate = p.last_update_date || 'No updates yet';
      const color = this.getStatusColor(p.status);
      
      card.innerHTML = `
        <div class="card h-100 shadow-sm border-0 project-card">
          <div class="card-body">
            <div class="d-flex justify-content-between align-items-start mb-2">
              <h5 class="card-title mb-0 fw-bold">${p.title}</h5>
              <span class="badge" style="background-color: ${color}">${p.status}</span>
            </div>
            <p class="text-muted small mb-3"><i class="bi bi-geo-alt"></i> ${p.municipality_name}</p>
            
            <div class="mb-3">
              <div class="d-flex justify-content-between small mb-1">
                <span>Progress</span>
                <span class="fw-bold">${progress}%</span>
              </div>
              <div class="progress" style="height: 8px;">
                <div class="progress-bar" role="progressbar" style="width: ${progress}%; background-color: ${color}" aria-valuenow="${progress}" aria-valuemin="0" aria-valuemax="100"></div>
              </div>
            </div>
            
            <p class="small text-muted mb-3"><i class="bi bi-clock-history"></i> Last updated: ${lastUpdate}</p>
            
            <button class="btn btn-primary w-100 btn-update" data-id="${p.id}" data-title="${p.title}" data-progress="${progress}">
              <i class="bi bi-pencil-square"></i> Update Progress
            </button>
          </div>
        </div>
      `;
      container.appendChild(card);
    });

    document.querySelectorAll('.btn-update').forEach(btn => {
      btn.addEventListener('click', (e) => {
        const t = e.currentTarget;
        this.showUpdateForm(t.dataset.id, t.dataset.title, t.dataset.progress);
      });
    });
  }

  async renderPendingUpdates() {
    const container = document.getElementById('pendingUpdatesList');
    if (!container) return;

    const updates = await this.db.getPendingUpdates();
    container.innerHTML = '';

    if (updates.length === 0) {
      container.innerHTML = '<div class="text-center py-3 text-muted small">No pending updates.</div>';
      return;
    }

    updates.forEach(u => {
      const div = document.createElement('div');
      div.className = 'd-flex justify-content-between align-items-center p-3 border-bottom';
      div.innerHTML = `
        <div>
          <div class="fw-bold mb-1">Project ID: ${u.project}</div>
          <div class="small text-muted">${u.progress_percent}% on ${u.update_date}</div>
        </div>
        <span class="badge bg-warning text-dark"><i class="bi bi-cloud-upload"></i> Pending sync</span>
      `;
      container.appendChild(div);
    });
  }

  showUpdateForm(projectId, title, currentProgress) {
    this.currentProjectId = projectId;
    document.getElementById('formProjectTitle').textContent = title;
    document.getElementById('progressPercent').value = currentProgress;
    document.getElementById('progressValue').textContent = currentProgress + '%';
    document.getElementById('updateNotes').value = '';
    document.getElementById('updateDate').value = new Date().toISOString().split('T')[0];
    document.getElementById('photoAttachment').value = '';
    
    const submitBtn = document.getElementById('submitUpdateBtn');
    if (navigator.onLine) {
      submitBtn.innerHTML = '<i class="bi bi-cloud-arrow-up"></i> Save & Queue';
    } else {
      submitBtn.innerHTML = '<i class="bi bi-save"></i> Save Offline';
    }

    const modal = new bootstrap.Modal(document.getElementById('updateModal'));
    modal.show();
  }

  async submitUpdate() {
    const progress = document.getElementById('progressPercent').value;
    const notes = document.getElementById('updateNotes').value;
    const date = document.getElementById('updateDate').value;
    const photoInput = document.getElementById('photoAttachment');
    
    let attachmentBase64 = "";
    if (photoInput.files.length > 0) {
      try {
        attachmentBase64 = await this.fileToBase64(photoInput.files[0]);
      } catch (e) {
        console.error("Error reading file", e);
        this.syncMgr.showToast('Error processing photo.', 'danger');
        return;
      }
    }

    const updateData = {
      client_id: crypto.randomUUID(),
      project: parseInt(this.currentProjectId),
      progress_percent: parseInt(progress),
      notes: notes,
      update_date: date,
      attachment_base64: attachmentBase64
    };

    await this.db.addPendingUpdate(updateData);
    
    const modalEl = document.getElementById('updateModal');
    const modal = bootstrap.Modal.getInstance(modalEl);
    modal.hide();
    
    this.syncMgr.showToast('Update saved offline.', 'success');
    await this.refreshUI();
  }

  fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.readAsDataURL(file);
      reader.onload = () => {
        // Remove data:image/jpeg;base64, prefix
        const result = reader.result.split(',')[1];
        resolve(result);
      };
      reader.onerror = error => reject(error);
    });
  }
}
