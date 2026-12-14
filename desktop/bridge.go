// Offline desktop adapter for ezBookkeeping v2.2.0
package main

import (
	"encoding/json"
	"github.com/mayswind/ezbookkeeping/pkg/converters/alipay"
	"github.com/mayswind/ezbookkeeping/pkg/converters/converter"
	ez "github.com/mayswind/ezbookkeeping/pkg/converters/default"
	"github.com/mayswind/ezbookkeeping/pkg/converters/wechat"
	"github.com/mayswind/ezbookkeeping/pkg/core"
	"github.com/mayswind/ezbookkeeping/pkg/models"
	"os"
	"time"
)

type importer interface {
	ParseImportedData(core.Context, *models.User, []byte, *time.Location, converter.TransactionDataImporterOptions, map[string]*models.Account, map[string]map[string]*models.TransactionCategory, map[string]map[string]*models.TransactionCategory, map[string]map[string]*models.TransactionCategory, map[string]*models.TransactionTag) (models.ImportedTransactionSlice, []*models.Account, []*models.TransactionCategory, []*models.TransactionCategory, []*models.TransactionCategory, []*models.TransactionTag, error)
}

func main() {
	if len(os.Args) != 3 {
		os.Exit(2)
	}
	imp := map[string]importer{"wx": wechat.WeChatPayTransactionDataCsvFileImporter, "xlsx": wechat.WeChatPayTransactionDataXlsxFileImporter, "ali": alipay.AlipayAppTransactionDataCsvFileImporter, "web": alipay.AlipayWebTransactionDataCsvFileImporter, "ez": ez.DefaultTransactionDataCSVFileConverter, "tsv": ez.DefaultTransactionDataTSVFileConverter}[os.Args[1]]
	b, e := os.ReadFile(os.Args[2])
	if e != nil || imp == nil {
		os.Exit(3)
	}
	zone := time.FixedZone("UTC+8", 28800)
	rows, _, _, _, _, _, err := imp.ParseImportedData(core.NewNullContext(), &models.User{Uid: 1, DefaultCurrency: "CNY"}, b, zone, converter.DefaultImporterOptions, nil, nil, nil, nil, nil)
	if err != nil {
		os.Exit(4)
	}
	out := []map[string]any{}
	for _, r := range rows {
		out = append(out, map[string]any{"date": time.UnixMilli(r.TransactionTime).In(zone).Format("2006-01-02 15:04:05"), "kind": int(r.Type), "value": r.Amount, "cat": r.OriginalCategoryName, "note": r.Comment, "src": r.OriginalSourceAccountName, "dst": r.OriginalDestinationAccountName, "currency": r.OriginalSourceAccountCurrency, "other": r.OriginalDestinationAccountCurrency})
	}
	json.NewEncoder(os.Stdout).Encode(out)
}
