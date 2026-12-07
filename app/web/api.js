export const operations = {
  login: `mutation Login($input:LoginInput!){login(input:$input){sessionToken user{id name role status investorId brokerId}}}`,
  register: `mutation Register($input:RegisterInput!){register(input:$input){sessionToken user{id name role status investorId brokerId}}}`,
  me: `query Me{me{id name role status investorId brokerId}}`,
  portfolios: `query Portfolios{myPortfolios{id name baseCurrency status currentValue currentReturn updatedAt}}`,
  assets: `query Assets($filter:AssetFilterInput,$sort:AssetSortInput,$page:PageInput){assets(filter:$filter,sort:$sort,pagination:$page){nodes{id ticker name currentPrice currency status priceVersion updatedAt category{id name description isActive}} totalCount pageInfo{hasNextPage}}}`,
  categories: `query Categories{assetCategories{id name description isActive}}`,
  detail: `query Details($id:ID!){portfolio(id:$id){portfolio{id name baseCurrency status currentValue currentReturn updatedAt} positions{id quantity averagePrice currentPrice currentValue asset{id ticker name currency status currentPrice category{id name isActive}}} analytics{currentValue returnRate tradeVolume netFundsFlow investmentBase cashBalance netAssetValue financialResult updatedAt allocation{assetId categoryId currency quantity currentPrice currentValue weight}} reports{id portfolioId period{from to} generatedAt status snapshot}}}`,
  funds: `query Funds($id:ID!){fundsOperations(portfolioId:$id){id type amount currency status occurredAt}}`,
  trades: `query Trades($id:ID!,$filter:TradeFilterInput,$page:PageInput){trades(portfolioId:$id,filter:$filter,sort:{field:OCCURRED_AT,direction:DESC},pagination:$page){nodes{id type quantity dealPrice amount status occurredAt asset{id ticker name currency}} totalCount pageInfo{hasNextPage}}}`,
  reports: `query Reports($id:ID!){investmentReports(portfolioId:$id){id portfolioId period{from to} generatedAt status snapshot}}`,
  notifications: `query Notifications{notifications{id type text status objectType objectId createdAt readAt}}`,
  users: `query Users{users{id name role status investorId brokerId}}`,
  createPortfolio: `mutation Create($input:CreatePortfolioInput!){createPortfolio(input:$input){id name baseCurrency status currentValue currentReturn updatedAt}}`,
  buyAsset: `mutation Buy($input:TradeInput!){buyAsset(input:$input){trade{id amount} portfolio{id currentValue}}}`,
  sellAsset: `mutation Sell($input:TradeInput!){sellAsset(input:$input){trade{id amount} portfolio{id currentValue}}}`,
  fundsOperation: `mutation FundsCommand($input:FundsOperationInput!){registerFundsOperation(input:$input){id type amount currency status}}`,
  generateReport: `mutation Report($input:GenerateReportInput!){generateInvestmentReport(input:$input){id portfolioId period{from to} generatedAt status snapshot}}`,
  markRead: `mutation Read($id:ID!){markNotificationRead(notificationId:$id){id status readAt}}`,
  setStatus: `mutation Status($input:SetUserStatusInput!){setUserStatus(input:$input){id name role status investorId brokerId}}`,
  category: `mutation Category($input:AssetCategoryInput!){manageAssetCategory(input:$input){id name description isActive}}`,
  addAsset: `mutation Add($input:AddAssetInput!){addAsset(input:$input){id name currentPrice}}`,
  price: `mutation Price($input:UpdateAssetPriceInput!){updateAssetPrice(input:$input){id currentPrice priceVersion}}`,
};
export class ApiError extends Error {
  constructor(message, code, trace) {
    super(message);
    this.code = code;
    this.trace = trace;
  }
}
export async function request(name, variables = {}, token = "") {
  const controller = new AbortController(),
    timer = setTimeout(() => controller.abort(), 35000);
  try {
    const response = await fetch("/graphql", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ query: operations[name], variables }),
      signal: controller.signal,
    });
    const result = await response.json();
    if (!response.ok || result.errors?.length) {
      const error = result.errors?.[0];
      throw new ApiError(
        error?.message || "Не удалось выполнить запрос.",
        error?.extensions?.code || "SERVICE_UNAVAILABLE",
        response.headers.get("X-Correlation-ID"),
      );
    }
    return result.data;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(
      "Не удалось получить ответ сервера.",
      "SERVICE_UNAVAILABLE",
    );
  } finally {
    clearTimeout(timer);
  }
}
