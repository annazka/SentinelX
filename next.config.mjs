export default {
  async redirects() {
    return [{ source: "/dashboard", destination: "/dashboard/index.html", permanent: false }];
  },
};
