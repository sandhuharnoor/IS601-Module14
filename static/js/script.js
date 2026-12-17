const form = document.querySelector('form');

const notice = document.querySelector('[role=status]');
const error = document.querySelector('[role=alert]');
const key = 'orbit.access';


if (form && form.id !== 'calculator') setupAuth();
if (form?.id === 'calculator' || document.querySelector('article[data-id]')) setupDashboard();

function setupAuth() {
  const register = form.id === 'register';
  const submit = form.querySelector('button');
  function validate(data) {
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(data.email) || !form.elements.email.validity.valid)
      return 'Enter a valid email address.';
    if (register) {
      if (!data.first_name || !data.last_name) return 'Enter your first and last name.';
      if (!/^[a-zA-Z0-9_.-]{3,50}$/.test(data.username))
        return 'Use 3–50 letters, numbers, periods, underscores or hyphens for your username.';
      const p = data.password;
      if (p.length < 8) return 'Use at least 8 characters for your password.';
      if (!/[A-Z]/.test(p) || !/[a-z]/.test(p) || !/[0-9]/.test(p) || !/[!@#$%^&*()_+=\[\]{}|;:,.<>?\-]/.test(p))
        return 'Include uppercase, lowercase, a number and a special character such as !.';
      if (p !== data.confirm_password) return 'Passwords do not match.';
    }
    if (!data.password) return 'Enter your password.';
  }
  
  form.onsubmit = async event => {
    event.preventDefault();
    notice.textContent = '';
    const data = Object.fromEntries(new FormData(form));
    for (const field of ['first_name','last_name','username','email'])
      if (field in data) data[field] = data[field].trim();
    error.textContent = validate(data) || '';
    if (error.textContent) return;
    submit.disabled = true;
    try {
      const response = await fetch('/' + form.id, {
        method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(data)
      });
      if (response.status === 401) {
        error.textContent = 'Invalid email or password.';
      } else if (!response.ok) {
        const {detail} = await response.json();
        error.textContent = typeof detail === 'string' ? detail : 'Check your details and try again.';
      } else if (register) {
        sessionStorage.removeItem(key);
        form.reset();
        notice.textContent = 'Registration successful. You can now sign in.';
        document.querySelector('footer a').focus();
      } else {
        const {access_token} = await response.json();
        sessionStorage.setItem(key, access_token);
        location.replace("/dashboard");
        form.reset();
      }
    } catch {
      error.textContent = 'Could not connect to your account. Please retry.';
    } finally {
      submit.disabled = false;
    }
  };
}

function setupDashboard() {
  const token = sessionStorage.getItem(key);
  const list = document.querySelector('#history');
  const page = document.querySelector('article[data-id]');
  const path = page ? '/calculations/' + page.dataset.id : '/calculations';
  const symbols = {addition: '+', subtraction: '−', multiplication: '×', division: '÷'};
  function signOut() {
    sessionStorage.removeItem(key);
    location.replace('/login');
  }
  if (!token) return signOut();
  document.querySelector('#logout')?.addEventListener('click', signOut);
  async function request(url, options = {}) {
    const response = await fetch(url, {
      ...options,
      headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + token}
    });
    if (response.status === 401) signOut();
    if (response.status === 404) throw Error('Calculation not found. Return to your history.');
    if (response.status === 422 || response.status === 400) throw Error('Check your operation and numbers. The result must be finite.');
    if (!response.ok) throw Error('Unable to complete the request. Please try again.');
    return response;
  }
  const equation = r => r.inputs.join(' ' + symbols[r.type] + ' ') + ' = ' + r.result;
  function report(e) {
    error.textContent = e instanceof TypeError ? 'Connection lost. Refresh and try again.' : e.message;
  }
  function row(record) {
    const item = document.createElement('li');
    const expression = document.createElement('span');
    expression.textContent = equation(record);
    const actions = document.createElement('nav');
    for (const action of ['View','Edit']) {
      const link = document.createElement('a');
      link.textContent = action;
      link.href = '/dashboard/' + action.toLowerCase() + '/' + record.id;
      actions.append(link);
    }
    const remove = document.createElement('button');
    remove.textContent = 'Delete';
    remove.onclick = async () => {
      if (!confirm('Delete ' + equation(record) + '?')) return;
      remove.disabled = true;
      try {
        await request('/calculations/' + record.id, {method:'DELETE'});
        await refresh('Calculation deleted.');
      } catch(e) {
        report(e);
        remove.disabled = false;
      }
    };
    actions.append(remove);
    item.append(expression, actions);
    return item;
  }
  async function refresh(message) {
    const records = await (await request(path)).json();
    list.replaceChildren(...records.map(row));
    if (!records.length) list.textContent = 'No calculations yet.';
    error.textContent = '';
    notice.textContent = message + ' Saved calculations: ' + records.length;
    form.hidden = false;
  }
  async function details() {
    const record = await (await request(path)).json();
    document.querySelector('#equation').textContent = equation(record);
    if (form) {
      form.elements.type.value = record.type;
      form.elements.inputs.value = record.inputs.join(', ');
      form.hidden = false;
    } else {
      const fields = {Operation: record.type, Numbers: record.inputs.join(', '), Result: record.result,
        'Calculation ID': record.id, Created: record.created_at, Updated: record.updated_at};
      for (const [name,value] of Object.entries(fields)) {
        const label = document.createElement('dt');
        const data = document.createElement('dd');
        label.textContent = name;
        data.textContent = value;
        document.querySelector('dl').append(label,data);
      }
    }
    page.hidden = false;
  }
  if (form) form.onsubmit = async event => {
    event.preventDefault();
    const parts = form.elements.inputs.value.split(',').map(value => value.trim());
    const inputs = parts.map(Number);
    const type = form.elements.type.value;
    if (!Object.hasOwn(symbols,type)) return report(Error('Select a valid operation.'));
    if (parts.length < 2 || parts.some(x => !/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(x)) || !inputs.every(Number.isFinite))
      return report(Error('Enter at least two numbers separated by commas.'));
    if (type === 'division' && inputs.slice(1).includes(0))
      return report(Error('Cannot divide by zero.'));
    const button = form.querySelector('button');
    button.disabled = true;
    try {
      await request(path, {method:page ? 'PUT':'POST', body:JSON.stringify({type, inputs})});
      if (page) location.replace('/dashboard/view/' + page.dataset.id);
      else {
        await refresh('Calculation added.');
      }
    } catch(e) {
      report(e);
    } finally {
      button.disabled = false;
    }
  };
  (page ? details() : refresh('Login successful.')).catch(report);
}
