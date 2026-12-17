import * as React from 'react';
import * as ReactDOM from 'react-dom/client';
import { Main } from './main';

const uuid = document.currentScript?.getAttribute('uuid') || 'root';
const host = document.getElementById(uuid);
if (host) {
  ReactDOM.createRoot(host).render(<Main uuid={uuid} />);
}
