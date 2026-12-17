/* eslint-disable @typescript-eslint/no-var-requires */
// One source tree, two builds:
//   --env bbb=40  -> dist/bbb40/  (BigBlueButton 4.0, plugin SDK 0.1.x / 1.0.0-beta)
//   --env bbb=30  -> dist/bbb30/  (BigBlueButton 3.0, plugin SDK 0.0.x)
// The SDK import 'bigbluebutton-html-plugin-sdk' is aliased to the matching
// npm alias package (sdk-bbb40 / sdk-bbb30) so the source never changes.
const path = require('path');
const CopyWebpackPlugin = require('copy-webpack-plugin');

module.exports = (env = {}) => {
  const bbb = String(env.bbb || '40');
  if (!['30', '40'].includes(bbb)) throw new Error(`--env bbb must be 30 or 40, got ${bbb}`);
  const sdk = path.resolve(__dirname, 'node_modules', `sdk-bbb${bbb}`);
  return {
    entry: './src/index.tsx',
    output: {
      path: path.resolve(__dirname, 'dist', `bbb${bbb}`),
      filename: 'LiveMinutes.js',
      library: 'LiveMinutes',
      libraryTarget: 'umd',
      publicPath: '/',
      globalObject: 'this',
      clean: true,
    },
    devServer: {
      allowedHosts: 'all',
      port: 4701,
      host: '0.0.0.0',
      hot: false,
      liveReload: false,
      client: { overlay: false },
      static: { directory: path.resolve(__dirname, 'dist', `bbb${bbb}`) },
      setupMiddlewares: (middlewares, devServer) => {
        devServer.app.get('/manifest.json', (req, res) => {
          res.sendFile(path.resolve(__dirname, `manifest.bbb${bbb}.json`));
        });
        return middlewares;
      },
    },
    module: {
      rules: [{
        test: /\.tsx?$/,
        exclude: /node_modules/,
        use: { loader: 'ts-loader', options: { configFile: bbb === '30' ? 'tsconfig.bbb30.json' : 'tsconfig.json' } },
      }],
    },
    resolve: {
      extensions: ['.js', '.jsx', '.tsx', '.ts'],
      alias: { 'bigbluebutton-html-plugin-sdk$': sdk },
    },
    plugins: [
      new CopyWebpackPlugin({
        patterns: [
          { from: `manifest.bbb${bbb}.json`, to: 'manifest.json' },
          { from: '../LICENSE', to: 'LICENSE', toType: 'file' },
        ],
      }),
    ],
    performance: { hints: false },
  };
};
