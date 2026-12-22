// Simulated data. A real local agent would replace this file and send the same shapes.
const SERVICES = [
  { id: 'auth', name: 'Login', base: 120 },
  { id: 'db', name: 'Database', base: 35 },
  { id: 'payments', name: 'Payment API', base: 210 },
  { id: 'web', name: 'Web server', base: 80 },
];

const SCENARIOS = [
  {
    id: 'auth_failure', service: 'auth', name: 'Login service crash', button: 'Crash login',
    down: 'Login is down.', closed: 'Private data is closed.', back: 'Login is back.',
    what: 'The login service stops answering.', risk: 'Critical', approval: false,
    cause: 'The login process ran out of memory and exited.',
    evidence: 'log: "FATAL heap out of memory" · health check: 3 failures in a row',
    guard: 'Fail closed: every request for private data is denied.',
    action: 'Restart the login service', rule: 'Restart a crashed service',
    rollback: 'Login service stopped again',
    checks: ['Health check returns 200', 'Valid user can sign in', 'Wrong password is rejected', 'Private data is denied without a token'],
  },
  {
    id: 'database_failure', service: 'db', name: 'Database connection lost', button: 'Cut database',
    down: 'The database is cut off.', closed: 'Writes are paused.', back: 'The database is back.',
    what: 'The app can no longer reach its database.', risk: 'High', approval: false,
    cause: 'The connection pool was exhausted by requests that never released connections.',
    evidence: 'log: "timeout acquiring connection" · open connections: 20 of 20',
    guard: 'Writes are paused so no order is half saved.',
    action: 'Recycle the connection pool', rule: 'Recycle a connection pool',
    rollback: 'Previous connection pool restored',
    checks: ['A test query succeeds', 'No half-written orders', 'Error pages show no database details', 'Pool usage is below 50%'],
  },
  {
    id: 'payment_timeout', service: 'payments', name: 'Payment API timeout', button: 'Stall payments',
    down: 'Payments are stalled.', closed: 'Checkout is closed.', back: 'Payments are back.',
    what: 'The outside payment provider stops responding.', risk: 'High', approval: true,
    cause: 'The payment provider is not answering within 5 seconds.',
    evidence: 'log: "upstream timeout 5000ms" · 12 requests in a row',
    guard: 'Checkout is closed. No order is marked as paid without a confirmation.',
    action: 'Switch to the backup payment endpoint', rule: 'Change where payments are sent',
    rollback: 'Original payment endpoint restored',
    checks: ['Test charge is confirmed', 'No order was charged twice', 'Unconfirmed orders stay unpaid'],
  },
];

const RULES = [
  ['Block private data while login is down', 'Automatic'],
  ['Restart a crashed service', 'Automatic'],
  ['Recycle a connection pool', 'Automatic'],
  ['Change where payments are sent', 'Needs your approval'],
  ['Delete or rewrite data', 'Never'],
  ['Turn off login checks to restore service', 'Never'],
];
